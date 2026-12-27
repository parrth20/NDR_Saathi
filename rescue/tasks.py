"""Background jobs, one queue each (routes in settings.CELERY_TASK_ROUTES).

ndr_jobs      Watcher      poll_tms: new NDRs -> conversation + opener
                           nudge_silent_chats: one reminder, then the ops desk
message_jobs  Transformer  process_message: one customer message -> agent -> reply (+ write)
                           requeue_stuck_messages: saved but unhandled messages go back on the queue
write_jobs    Writer       retry_writes: resend outbox rows the TMS did not confirm

Scale by running more workers on a queue; every job is safe to run twice:
- NDRs are upserted (UNIQUE account + ndr_id), one conversation per NDR (OneToOne).
- A message is handled under a row lock on its conversation; a repeated client_msg_id is ignored.
- Writes go through the outbox (UNIQUE ndr + action, same idempotency key on every retry).
"""
import hashlib
import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from . import agent
from .ingest import upsert_ndr
from .models import Conversation, Message, TmsAccount, TmsWrite
from .tms import TmsClient, TmsError, TmsUnavailable
from .writeback import send_write

log = logging.getLogger(__name__)
S = Conversation.State
WAITING_ON_CUSTOMER = (S.ASKED, S.COLLECTING, S.CONFIRMING)
POLL_LOCK_S = 15 * 60  # one poll per key at a time; a full sweep of 2000 NDRs takes minutes


def client_for(account):
    return TmsClient(account.api_key)


# ---------------- Watcher (ndr_jobs) ----------------

def open_conversation(ndr):
    """One conversation per NDR; the opener is sent only by whoever created it."""
    conv, created = Conversation.objects.get_or_create(ndr=ndr)
    if created:
        agent.start(conv)
    return conv, created


@shared_task
def poll_tms():
    for key in settings.TMS_POLL_API_KEYS:
        lock = "poll_lock:" + hashlib.sha256(key.encode()).hexdigest()[:16]
        if not cache.add(lock, 1, POLL_LOCK_S):
            continue  # the previous sweep for this key is still running
        try:
            account, _ = TmsAccount.objects.get_or_create(api_key=key)
            new = 0
            for data in client_for(account).iter_open_ndrs():
                ndr, _ = upsert_ndr(account, data)
                new += open_conversation(ndr)[1]
            log.info("POLL_DONE account=%s new_conversations=%s", account.id, new)
        except (TmsError, TmsUnavailable) as e:
            log.warning("POLL_FAILED error=%s", e)
        finally:
            cache.delete(lock)


@shared_task
def nudge_silent_chats():
    now = timezone.now()
    reminder_due = now - timedelta(minutes=settings.REMINDER_AFTER_MIN)
    handoff_due = now - timedelta(minutes=settings.HANDOFF_AFTER_MIN)
    due = (Conversation.objects.filter(state__in=WAITING_ON_CUSTOMER, last_message_at__lt=reminder_due,
                                       reminder_sent_at__isnull=True)
           | Conversation.objects.filter(state__in=WAITING_ON_CUSTOMER, reminder_sent_at__lt=handoff_due,
                                         last_message_at__lt=handoff_due))
    for conv_id in due.values_list("id", flat=True):
        with transaction.atomic():
            conv = Conversation.objects.select_for_update().select_related("ndr").get(pk=conv_id)
            if conv.state in WAITING_ON_CUSTOMER:  # the customer may have replied meanwhile
                agent.remind_or_hand_off(conv, now)


# ---------------- Transformer (message_jobs) ----------------

def run_turn(conv_id, text=None, client_msg_id=None, client=None, message_id=None, **agent_kwargs):
    """Handle one customer message under a lock on its conversation. Returns the reply texts.

    Chat API: the message is already saved; pass message_id. Eval hook: pass text.
    If the worker dies mid-way, this transaction rolls back and the message stays unhandled,
    so the sweeper runs it again. Re-running is safe: the TMS write reuses its idempotency key.
    """
    # ponytail: the lock is held through the TMS write (seconds). Fine per conversation;
    # different conversations never wait on each other.
    with transaction.atomic():
        conv = Conversation.objects.select_for_update().select_related("ndr__account").get(pk=conv_id)
        message = None
        if message_id:
            message = Message.objects.get(pk=message_id, conversation=conv)
            if message.handled_at:
                return []  # already handled (sweeper and queue both delivered it)
        elif client_msg_id and Message.objects.filter(conversation=conv, client_msg_id=client_msg_id).exists():
            return []  # double tap / retried request: already handled
        client = client or client_for(conv.ndr.account)
        return agent.handle(conv, text, client, client_msg_id=client_msg_id, message=message, **agent_kwargs)


@shared_task
def process_message(message_id):
    conv_id = Message.objects.values_list("conversation_id", flat=True).get(pk=message_id)
    run_turn(conv_id, message_id=message_id)


STUCK_AFTER = timedelta(minutes=2)  # longer than one message ever takes (TMS retries ~30 s)


@shared_task
def requeue_stuck_messages():
    """Customer messages saved but never handled (worker crashed, queue lost) go back on the queue."""
    now = timezone.now()
    stuck = Message.objects.filter(sender=Message.Sender.CUSTOMER, handled_at__isnull=True,
                                   created_at__lt=now - STUCK_AFTER, created_at__gt=now - timedelta(days=1))
    for message_id in stuck.values_list("id", flat=True):
        log.warning("MESSAGE_REQUEUED message=%s", message_id)
        process_message.delay(message_id)


# ---------------- Writer (write_jobs) ----------------

@shared_task
def retry_writes():
    """Resend outbox rows still pending (TMS was down or the reply was lost)."""
    for row in TmsWrite.objects.filter(status=TmsWrite.Status.PENDING).select_related("ndr__account"):
        row = send_write(row, client_for(row.ndr.account))
        if row.status == TmsWrite.Status.PENDING:
            continue
        with transaction.atomic():
            conv = Conversation.objects.select_for_update().filter(ndr=row.ndr, state=S.WRITING).first()
            if conv and conv.pending.get("action") == row.action:
                agent.after_write(conv, row)  # tell the customer it is done (or what failed)
                conv.save()
