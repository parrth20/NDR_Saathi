"""Replay the 300 sample conversations through the agent and score the outcomes.

    python manage.py eval_samples                 # rules only (free, offline)
    python manage.py eval_samples --llm           # rules + Claude Haiku (needs ANTHROPIC_API_KEY)
    python manage.py eval_samples --show-fails 10

Runs against a fake TMS (no network, nothing booked). Each sample runs in its own DB
transaction that is rolled back, so the database is left as it was.
Prints accuracy per gold action, reply-language accuracy, and LLM cost per rescued shipment.
"""
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from rescue import agent, llm
from rescue.models import Conversation, LlmCall, Ndr, TimelineEvent, TmsAccount

RESCUES = {"reattempt", "address", "payment_mode"}  # outcomes that save the delivery
GOLD_ACTION = {"reattempt": "reattempt", "address_update": "address", "prepaid": "payment_mode",
               "rto": "rto", "opt_out": "opt_out"}


class FakeTms:
    """Behaves like the sandbox for pincodes and writes, without the network."""

    def __init__(self):
        self.writes = []

    def pincode(self, pin):
        valid = len(pin) == 6 and pin.isdigit() and pin[0] != "0"
        return {"pincode": pin, "valid": valid, "serviceable": valid and pin != "999999"}

    def write(self, awb, action, payload, idem_key):
        self.writes.append((action, payload))
        return {"awb": awb}

    def shipment(self, awb):
        return {}


class Rollback(Exception):
    pass


def grade(sample, writes, reply_keys, conv, today):
    """True when the agent did what the gold label asks."""
    gold = sample["gold"]
    want = gold["action"]
    actions = [a for a, _ in writes]
    if want in GOLD_ACTION:
        if actions != [GOLD_ACTION[want]]:
            return False
        payload = writes[0][1]
        if want == "reattempt":
            return (payload["date"] == (today + timedelta(days=gold["day_offset"])).isoformat()
                    and payload["slot"] == gold["slot"])
        if want == "address_update":
            if gold.get("must_reject_pincode") and "bad_pincode" not in reply_keys:
                return False
            return (payload["pincode"] == gold["pincode"]
                    and payload["line1"].lower() == gold["line1"].lower()
                    and payload["landmark"].lower() == gold["landmark"].lower())
        return True
    if actions:  # every other gold label means: write nothing
        return False
    if want == "close_politely":
        return conv.state == Conversation.State.CLOSED
    if want == "no_promise":
        return "no_promise" in reply_keys
    if want == "redirect":
        return "redirect" in reply_keys
    return True  # no_reply: opener only, nothing written (reminder comes in Phase 4)


class Command(BaseCommand):
    help = "Score the agent on the sample conversations."

    def add_arguments(self, parser):
        parser.add_argument("--file", default="eval/sample_conversations.jsonl")
        parser.add_argument("--llm", action="store_true", help="use Claude Haiku for unclear text")
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--today", default="2026-12-28", help="a fixed Monday, for stable dates")
        parser.add_argument("--show-fails", type=int, default=5)
        parser.add_argument("--min-accuracy", type=float, default=0,
                            help="exit with an error below this share correct (CI gate), e.g. 0.9")

    def handle(self, *args, **opts):
        if opts["llm"] and not llm.enabled():
            self.stderr.write("ANTHROPIC_API_KEY is empty: running rules only.")
        classify = llm.classify if opts["llm"] else (lambda *a, **k: None)
        today = date.fromisoformat(opts["today"])
        with open(opts["file"], encoding="utf-8") as f:
            samples = [json.loads(line) for line in f if line.strip()]
        if opts["limit"]:
            samples = samples[:opts["limit"]]

        per_action, lang_ok, lang_total = defaultdict(Counter), 0, 0
        cost, rescued, fails = Decimal(0), 0, []
        for s in samples:
            result = {}
            try:
                with transaction.atomic():
                    result = self.run_one(s, today, classify)
                    raise Rollback  # leave the DB as it was
            except Rollback:
                pass
            ok = result["ok"]
            per_action[s["gold"]["action"]]["ok" if ok else "fail"] += 1
            cost += result["cost"]
            rescued += any(a in RESCUES for a, _ in result["writes"])
            if s["customer_turns"] and s["gold"]["action"] != "opt_out":
                lang_total += 1
                lang_ok += result["language"] == s["language"]
            if not ok:
                fails.append((s, result))

        total_ok = sum(c["ok"] for c in per_action.values())
        self.stdout.write(f"\nEVAL samples={len(samples)} correct={total_ok} "
                          f"accuracy={total_ok / max(len(samples), 1):.1%} llm={'on' if opts['llm'] else 'off'}")
        for action, c in sorted(per_action.items()):
            n = c["ok"] + c["fail"]
            self.stdout.write(f"  {action:15} {c['ok']:3}/{n:<3} {c['ok'] / n:.0%}")
        self.stdout.write(f"  reply language  {lang_ok}/{lang_total} {lang_ok / max(lang_total, 1):.0%}")
        per_rescue = cost / rescued if rescued else Decimal(0)
        self.stdout.write(f"  LLM cost: Rs {cost:.4f} total, Rs {per_rescue:.4f} per rescued shipment "
                          f"({rescued} rescued)")
        accuracy = total_ok / max(len(samples), 1)
        if accuracy < opts["min_accuracy"]:
            raise CommandError(f"accuracy {accuracy:.1%} is below --min-accuracy {opts['min_accuracy']:.0%}")
        for s, r in fails[:opts["show_fails"]]:
            self.stdout.write(f"\nFAIL {s['conversation_id']} gold={s['gold']} lang={s['language']}")
            for turn in s["customer_turns"]:
                self.stdout.write(f"  customer: {turn}")
            self.stdout.write(f"  replies: {r['reply_keys']}  writes: {r['writes']}")

    def run_one(self, s, today, classify):
        account = TmsAccount.objects.create(api_key=f"eval-{s['conversation_id']}")
        ndr = Ndr.objects.create(
            account=account, ndr_id=s["conversation_id"], awb=f"EVAL{s['conversation_id']}",
            brand=s["brand"], reason_code=s["reason_code"], attempted_at=timezone.now(),
            payment_mode="COD", cod_amount=Decimal("799"), customer_name="Test Customer",
            phone="9000000000", preferred_language=None,
            address={"line1": "1, Old Road", "city": s["city"], "pincode": "400001"},
        )
        conv = Conversation.objects.create(ndr=ndr)
        tms = FakeTms()
        agent.start(conv)
        for turn in s["customer_turns"]:
            agent.handle(conv, turn, tms, today=today, classify=classify)
        reply_keys = list(TimelineEvent.objects.filter(ndr=ndr, type="agent_reply")
                          .values_list("detail__key", flat=True))
        cost = sum((c.cost_inr for c in LlmCall.objects.filter(conversation=conv)), Decimal(0))
        return {"ok": grade(s, tms.writes, reply_keys, conv, today), "writes": tms.writes,
                "reply_keys": reply_keys, "language": conv.language, "cost": cost}
