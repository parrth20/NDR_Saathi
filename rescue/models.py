"""Data model.

TmsAccount     one Dellivery TMS API key (eval tests bring their own key per run)
Ndr            one failed delivery attempt, as read from the TMS
Conversation   the chat with the customer about that NDR
Message        one chat line (agent, customer or ops)
TmsWrite       outbox: a fix waiting to be written to the TMS (at most one per NDR + action)
TimelineEvent  append-only history of everything that happened to a shipment
OptOut         customers who said STOP (by phone hash; checked before every send)
LlmCall        tokens and cost of each LLM call (for cost per rescued shipment)
"""
import hashlib
import secrets

from django.db import models


def new_chat_token():
    return secrets.token_urlsafe(16)


def phone_hash(phone):
    """Opt-outs are stored by hash, so the table itself holds no phone numbers."""
    return hashlib.sha256(phone.strip()[-10:].encode()).hexdigest()


class TmsAccount(models.Model):
    api_key = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"TMS key ...{self.api_key[-4:]}"


class Ndr(models.Model):
    class Reason(models.TextChoices):
        NOT_REACHABLE = "CUSTOMER_NOT_REACHABLE"
        COD_NOT_READY = "COD_NOT_READY"
        REFUSED = "CUSTOMER_REFUSED"
        FUTURE_DELIVERY = "FUTURE_DELIVERY_REQUESTED"
        ADDRESS_ISSUE = "ADDRESS_ISSUE"

    account = models.ForeignKey(TmsAccount, on_delete=models.CASCADE, related_name="ndrs")
    ndr_id = models.CharField(max_length=64)
    awb = models.CharField(max_length=64, db_index=True)
    brand = models.CharField(max_length=100)
    reason_code = models.CharField(max_length=40, choices=Reason.choices)
    courier_remark = models.CharField(max_length=200, blank=True)
    attempt_no = models.PositiveSmallIntegerField(default=1)
    attempted_at = models.DateTimeField()
    payment_mode = models.CharField(max_length=20)
    cod_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    customer_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)  # stays in our DB; never sent to the LLM or logs
    preferred_language = models.CharField(max_length=10, null=True, blank=True)
    address = models.JSONField(default=dict)  # {"line1", "city", "pincode"} as the TMS has it
    items = models.JSONField(default=list)
    raw = models.JSONField(default=dict)  # the full TMS record, for debugging
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account", "ndr_id"], name="one_row_per_ndr"),
        ]

    def __str__(self):
        return f"{self.awb} ({self.reason_code})"


class Conversation(models.Model):
    class State(models.TextChoices):
        NEW = "new"
        ASKED = "asked"  # opener sent, waiting for the first reply
        COLLECTING = "collecting"  # need more details (day, slot, address ...)
        CONFIRMING = "confirming"  # read the fix back, waiting for yes/no
        WRITING = "writing"  # confirmed, write-back in progress
        RESOLVED = "resolved"
        HANDED_TO_OPS = "handed_to_ops"
        TAKEN_OVER = "taken_over"  # a human from the ops desk is chatting
        OPTED_OUT = "opted_out"
        CLOSED = "closed"  # abuse or nothing to do

    ndr = models.OneToOneField(Ndr, on_delete=models.CASCADE, related_name="conversation")
    token = models.CharField(max_length=40, unique=True, default=new_chat_token)
    language = models.CharField(max_length=10, default="en")  # en | hinglish | hi | ta
    state = models.CharField(max_length=20, choices=State.choices, default=State.NEW)
    pending = models.JSONField(default=dict, blank=True)  # fix collected so far / awaiting "yes"
    outcome_action = models.CharField(max_length=20, blank=True)
    taken_over_by = models.CharField(max_length=60, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    last_message_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    OUTCOME_LABELS = {"reattempt": "Re-attempt booked", "address": "Address fixed",
                      "payment_mode": "Switched to prepaid", "rto": "Returned (RTO)", "ops": "Resolved by ops"}

    @property
    def outcome_label(self):
        return self.OUTCOME_LABELS.get(self.outcome_action, self.outcome_action)

    def __str__(self):
        return f"chat {self.id} for {self.ndr.awb}"


class Message(models.Model):
    class Sender(models.TextChoices):
        AGENT = "agent"
        CUSTOMER = "customer"
        OPS = "ops"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.CharField(max_length=10, choices=Sender.choices)
    text = models.TextField()
    client_msg_id = models.CharField(max_length=64, null=True, blank=True)  # dedupes double taps
    # Customer messages: set once the agent has acted on it. Saved first and handled later, so a
    # worker crash never loses a message: the sweeper (tasks.py) queues unhandled ones again.
    handled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["conversation", "client_msg_id"], name="no_duplicate_send"),
        ]


class TmsWrite(models.Model):
    """Outbox row. UNIQUE(ndr, action): we can never queue two re-attempts for one NDR."""

    class Action(models.TextChoices):
        REATTEMPT = "reattempt"
        ADDRESS = "address"
        PAYMENT_MODE = "payment_mode"
        RTO = "rto"
        OPT_OUT = "opt_out"

    class Status(models.TextChoices):
        PENDING = "pending"
        SUCCEEDED = "succeeded"
        VERIFIED = "verified"  # reply was lost, but the TMS shows our change
        FAILED = "failed"

    ndr = models.ForeignKey(Ndr, on_delete=models.CASCADE, related_name="writes")
    action = models.CharField(max_length=20, choices=Action.choices)
    payload = models.JSONField(default=dict)
    idempotency_key = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    tries = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ndr", "action"], name="one_write_per_action"),
        ]


class TimelineEvent(models.Model):
    ndr = models.ForeignKey(Ndr, on_delete=models.CASCADE, related_name="timeline")
    type = models.CharField(max_length=40)  # ndr_ingested, message_in, tms_write_succeeded ...
    detail = models.JSONField(default=dict, blank=True)  # masked: no phone or address
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["at", "id"]


class OptOut(models.Model):
    phone_hash = models.CharField(max_length=64, primary_key=True)
    source = models.CharField(max_length=20, default="chat")
    created_at = models.DateTimeField(auto_now_add=True)


class LlmCall(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="llm_calls")
    model = models.CharField(max_length=60)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cost_inr = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


def record(ndr, type, **detail):
    """Add one line to a shipment's timeline. Keep detail free of phone/address."""
    return TimelineEvent.objects.create(ndr=ndr, type=type, detail=detail)
