"""Watcher, Transformer, Writer and the API, with a fake TMS (no network, no broker)."""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from rescue import tasks
from rescue.models import Conversation, Message, TmsAccount, TmsWrite
from rescue.tms import TmsError, TmsUnavailable

from .test_models import make_ndr

NDR = {"ndr_id": "NDRX1", "awb": "AWBX1", "brand": "Plum", "reason_code": "CUSTOMER_NOT_REACHABLE",
       "attempted_at": "2026-12-26T10:00:00Z", "payment_mode": "COD", "cod_amount": 399,
       "customer": {"name": "Kavya Sharma", "phone": "9167021521", "preferred_language": None},
       "address": {"line1": "108, Civil Lines", "city": "Mumbai", "pincode": "400013"}}


class FakeTms:
    def __init__(self, ndrs=(NDR,), fail=None):
        self.ndrs, self.fail, self.writes = list(ndrs), fail, []

    def iter_open_ndrs(self):
        return iter(self.ndrs)

    def get_ndr(self, awb):
        if self.fail:
            raise self.fail
        return next((n for n in self.ndrs if n["awb"] == awb), None)

    def pincode(self, pin):
        return {"valid": True, "serviceable": True}

    def write(self, awb, action, payload, key):
        if self.fail:
            raise self.fail
        self.writes.append((action, payload))

    def shipment(self, awb):
        return {}


def no_llm(*a, **k):
    return None


@override_settings(TMS_POLL_API_KEYS=["poll-key"])
class WatcherTest(TestCase):
    def setUp(self):
        cache.clear()
        self.tms = FakeTms()
        patcher = mock.patch.object(tasks, "client_for", return_value=self.tms)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_poll_opens_one_conversation_per_ndr(self):
        tasks.poll_tms()
        tasks.poll_tms()  # second sweep: same NDR, no second opener
        conv = Conversation.objects.get()
        self.assertEqual(conv.state, Conversation.State.ASKED)
        self.assertEqual(conv.messages.count(), 1)

    def test_poll_skips_while_previous_sweep_runs(self):
        with mock.patch.object(tasks.cache, "add", return_value=False):
            tasks.poll_tms()
        self.assertFalse(Conversation.objects.exists())

    def test_one_reminder_then_ops(self):
        tasks.poll_tms()
        conv = Conversation.objects.get()
        Conversation.objects.filter(pk=conv.pk).update(last_message_at=timezone.now() - timedelta(minutes=31))
        tasks.nudge_silent_chats()
        tasks.nudge_silent_chats()  # still within the handoff wait: no second reminder
        conv.refresh_from_db()
        self.assertIsNotNone(conv.reminder_sent_at)
        self.assertEqual(conv.messages.count(), 2)
        long_ago = timezone.now() - timedelta(minutes=121)
        Conversation.objects.filter(pk=conv.pk).update(last_message_at=long_ago, reminder_sent_at=long_ago)
        tasks.nudge_silent_chats()
        conv.refresh_from_db()
        self.assertEqual(conv.state, Conversation.State.HANDED_TO_OPS)
        self.assertEqual(conv.messages.count(), 2)


class TransformerWriterTest(TestCase):
    def setUp(self):
        self.account = TmsAccount.objects.create(api_key="k")
        self.conv = Conversation.objects.create(ndr=make_ndr(self.account), state=Conversation.State.ASKED)
        self.tms = FakeTms()

    def turn(self, text, msg_id=None):
        return tasks.run_turn(self.conv.id, text, msg_id, client=self.tms, classify=no_llm)

    def test_repeated_client_msg_id_handled_once(self):
        self.assertEqual(len(self.turn("tomorrow morning", "m1")), 1)
        self.assertEqual(self.turn("tomorrow morning", "m1"), [])
        self.assertEqual(Message.objects.filter(sender="customer").count(), 1)

    def test_writer_finishes_after_tms_comes_back(self):
        self.turn("tomorrow morning")
        self.tms.fail = TmsUnavailable("down")
        self.turn("yes")
        self.assertEqual(TmsWrite.objects.get().status, TmsWrite.Status.PENDING)
        self.tms.fail = None
        with mock.patch.object(tasks, "client_for", return_value=self.tms):
            tasks.retry_writes()
            tasks.retry_writes()  # nothing left to send
        self.conv.refresh_from_db()
        self.assertEqual(self.conv.state, Conversation.State.RESOLVED)
        self.assertEqual(len(self.tms.writes), 1)
        self.assertTrue(self.conv.messages.last().text.startswith("Done"))


@override_settings(EVAL_HOOKS=True, LLM_MODEL="x", ANTHROPIC_API_KEY="")
class EvalHookTest(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.tms = FakeTms()
        patcher = mock.patch.object(tasks, "client_for", return_value=self.tms)
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self):
        return self.api.post("/api/eval/conversations", {"awb": "AWBX1", "tms_api_key": "key"}, format="json")

    def test_full_flow_returns_after_write(self):
        r = self.start()
        self.assertEqual(r.status_code, 201)
        conv_id = r.json()["conversation_id"]
        self.assertIn("Kavya", r.json()["messages"][0]["text"])
        url = f"/api/eval/conversations/{conv_id}/messages"
        self.api.post(url, {"text": "Deliver tomorrow evening"}, format="json")
        r = self.api.post(url, {"text": "yes"}, format="json")
        self.assertTrue(r.json()["messages"][0]["text"].startswith("Done"))
        self.assertEqual(self.tms.writes[0][0], "reattempt")  # written before the response

    def test_start_twice_same_conversation(self):
        self.assertEqual(self.start().json()["conversation_id"], self.start().json()["conversation_id"])
        self.assertEqual(Message.objects.count(), 1)

    def test_unknown_awb_and_bad_key(self):
        r = self.api.post("/api/eval/conversations", {"awb": "NOPE1", "tms_api_key": "key"}, format="json")
        self.assertEqual(r.status_code, 404)
        self.tms.fail = TmsError(401, "UNAUTHORIZED", "bad key")
        self.assertEqual(self.start().status_code, 401)

    def test_bad_input_rejected(self):
        r = self.api.post("/api/eval/conversations", {"awb": "../../x", "tms_api_key": "k"}, format="json")
        self.assertEqual(r.status_code, 400)

    @override_settings(EVAL_HOOKS=False)
    def test_hooks_off_in_production(self):
        self.assertEqual(self.start().status_code, 404)


class ChatApiTest(TestCase):
    def setUp(self):
        cache.clear()
        self.conv = Conversation.objects.create(ndr=make_ndr(TmsAccount.objects.create(api_key="k")))

    def test_post_queues_and_get_lists(self):
        api = APIClient()
        with mock.patch.object(tasks.process_message, "delay") as delay:
            r = api.post(f"/api/chat/{self.conv.token}/messages", {"text": "hi", "client_msg_id": "a1"}, format="json")
            api.post(f"/api/chat/{self.conv.token}/messages", {"text": "hi", "client_msg_id": "a1"}, format="json")
        self.assertEqual(r.status_code, 202)
        message = Message.objects.get()  # saved before the worker runs; the double tap is not
        delay.assert_called_once_with(message.id)
        self.assertIn("hi", api.get(f"/api/chat/{self.conv.token}").content.decode())
        self.assertEqual(api.get(f"/api/chat/{self.conv.token}").status_code, 200)
        self.assertEqual(api.get("/api/chat/wrong-token").status_code, 404)

    @mock.patch.object(ScopedRateThrottle, "THROTTLE_RATES", {"chat": "2/min", "chat_read": "2/min", "eval": "2/min"})
    def test_flood_is_throttled(self):
        api = APIClient()
        codes = [api.get(f"/api/chat/{self.conv.token}").status_code for _ in range(3)]
        self.assertEqual(codes[-1], 429)
