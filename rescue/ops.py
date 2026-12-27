"""Ops console (staff only) and the customer chat page. Server-rendered, no JS framework.

/c/<token>             customer chat page (polls /api/chat/<token>)
/ops/                  conversations: filters by state, reason, language, brand, AWB
/ops/c/<id>            one conversation: messages, timeline, TMS writes, take over / reply
/ops/metrics           pilot metrics: rescue rate, RTO share, time to resolve, LLM cost
"""
import statistics
from collections import Counter
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .agent import is_opted_out
from .models import Conversation, LlmCall, Message, Ndr, TmsWrite, record
from .nlp import MAX_CHARS
from .pii import mask_phone

S = Conversation.State
RESCUES = ("reattempt", "address", "payment_mode")
staff = user_passes_test(lambda u: u.is_active and u.is_staff, login_url="/ops/login")
LOGIN_MAX_FAILS, LOGIN_LOCK_S = 10, 15 * 60


def client_ip(request):
    # nginx sets X-Real-IP (Phase 6); the API port is bound to 127.0.0.1, so it can't be faked.
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")


class OpsLogin(LoginView):
    """Django login with a brute-force guard: 10 wrong passwords per IP -> 15 min lockout."""
    template_name = "rescue/login.html"

    def post(self, request, *args, **kwargs):
        if cache.get(f"login_fail:{client_ip(request)}", 0) >= LOGIN_MAX_FAILS:
            return HttpResponse("Too many attempts. Try again in 15 minutes.", status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = f"login_fail:{client_ip(self.request)}"
        cache.add(key, 0, LOGIN_LOCK_S)
        cache.incr(key)
        return super().form_invalid(form)


def chat_page(request, token):
    conv = get_object_or_404(Conversation.objects.select_related("ndr"), token=token)
    return render(request, "rescue/chat.html", {"token": conv.token, "brand": conv.ndr.brand})


@staff
def conversation_list(request):
    f = {k: request.GET.get(k, "").strip() for k in ("state", "reason", "language", "brand", "q")}
    qs = Conversation.objects.select_related("ndr").order_by(F("last_message_at").desc(nulls_last=True))
    if f["state"]:
        qs = qs.filter(state=f["state"])
    if f["reason"]:
        qs = qs.filter(ndr__reason_code=f["reason"])
    if f["language"]:
        qs = qs.filter(language=f["language"])
    if f["brand"]:
        qs = qs.filter(ndr__brand=f["brand"])
    if f["q"]:
        qs = qs.filter(ndr__awb__icontains=f["q"])
    return render(request, "rescue/ops_list.html", {
        "page": Paginator(qs, 50).get_page(request.GET.get("page")),
        "f": f,
        "query": urlencode({k: v for k, v in f.items() if v}),  # keeps filters on page links
        "states": S.choices,
        "reasons": Ndr.Reason.choices,
        "languages": settings.LANGUAGES_SUPPORTED,
        "brands": Ndr.objects.values_list("brand", flat=True).distinct().order_by("brand"),
    })


@staff
def conversation_detail(request, pk):
    if request.method == "POST":
        _act(request, pk)
        return redirect("ops_conversation", pk=pk)  # POST-redirect-GET: refresh never re-sends
    conv = get_object_or_404(Conversation.objects.select_related("ndr"), pk=pk)
    ndr = conv.ndr
    return render(request, "rescue/ops_conversation.html", {
        "conv": conv,
        "ndr": ndr,
        "phone": mask_phone(ndr.phone),
        "opted_out": is_opted_out(ndr),
        "chat_messages": conv.messages.all(),
        "timeline": ndr.timeline.all(),
        "writes": ndr.writes.all(),
        "chat_url": request.build_absolute_uri(f"/c/{conv.token}"),
        "max_chars": MAX_CHARS,
    })


def _act(request, pk):
    """Ops actions. Locked like the workers, so a bot reply and an ops action never interleave."""
    action, who = request.POST.get("action"), request.user.get_username()
    with transaction.atomic():
        conv = Conversation.objects.select_for_update().select_related("ndr").get(pk=pk)
        ndr = conv.ndr
        if action == "take_over" and conv.state != S.OPTED_OUT:
            conv.state, conv.taken_over_by = S.TAKEN_OVER, who
            record(ndr, "taken_over", by=who)
        elif action == "hand_back" and conv.state == S.TAKEN_OVER:
            conv.state, conv.pending, conv.taken_over_by = S.ASKED, {}, ""
            record(ndr, "handed_back_to_bot", by=who)
        elif action == "resolve" and conv.state != S.OPTED_OUT:
            conv.state, conv.outcome_action, conv.resolved_at = S.RESOLVED, "ops", timezone.now()
            record(ndr, "resolved_by_ops", by=who)
        elif action == "send" and conv.state == S.TAKEN_OVER:
            text = request.POST.get("text", "").strip()[:MAX_CHARS]
            if text and not is_opted_out(ndr):  # STOP is final, for humans too
                Message.objects.create(conversation=conv, sender=Message.Sender.OPS, text=text)
                record(ndr, "ops_message", by=who)  # text stays in the chat, not the timeline
        conv.save()


def compute_metrics():
    convs = Conversation.objects.all()
    total = convs.count()
    states = dict(convs.values_list("state").annotate(n=Count("id")))
    # By outcome, not state: a chat taken over after its write still counts as rescued.
    outcomes = Counter(convs.exclude(outcome_action="").values_list("outcome_action", flat=True))
    rescued = sum(outcomes[a] for a in RESCUES)
    minutes = [(r - o).total_seconds() / 60
               for o, r in convs.filter(resolved_at__isnull=False).values_list("opened_at", "resolved_at")]
    llm = LlmCall.objects.aggregate(cost=Sum("cost_inr"), calls=Count("id"))
    cost = llm["cost"] or 0
    pct = lambda n: f"{100 * n / total:.0f}%" if total else "-"  # noqa: E731
    brands = []
    for row in convs.values("ndr__brand").annotate(n=Count("id")).order_by("-n"):
        b = convs.filter(ndr__brand=row["ndr__brand"])
        brands.append({"brand": row["ndr__brand"], "total": row["n"],
                       "rescued": b.filter(outcome_action__in=RESCUES).count(),
                       "rto": b.filter(outcome_action="rto").count()})
    return {
        "total": total,
        "headline": [
            ("Rescued (re-attempt, address, prepaid)", rescued, pct(rescued)),
            ("Returned to origin (RTO)", outcomes["rto"], pct(outcomes["rto"])),
            ("Opted out", states.get(S.OPTED_OUT, 0), pct(states.get(S.OPTED_OUT, 0))),
            ("Handed to ops", states.get(S.HANDED_TO_OPS, 0), pct(states.get(S.HANDED_TO_OPS, 0))),
            ("Waiting on customer", sum(states.get(s, 0) for s in (S.ASKED, S.COLLECTING, S.CONFIRMING)), ""),
            ("Reminders sent", convs.filter(reminder_sent_at__isnull=False).count(), ""),
        ],
        "median_resolve_min": f"{statistics.median(minutes):.0f}" if minutes else "-",
        "outcomes": sorted(outcomes.items()),
        "states": sorted(states.items()),
        "writes": sorted(TmsWrite.objects.values_list("status").annotate(n=Count("id"))),
        "llm_calls": llm["calls"],
        "llm_cost": f"{cost:.2f}",
        "cost_per_rescue": f"{cost / rescued:.4f}" if rescued else "-",
        "brands": brands,
    }


@staff
def metrics(request):
    return render(request, "rescue/ops_metrics.html", compute_metrics())
