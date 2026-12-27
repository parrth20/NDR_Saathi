"""Bugs found in the external review (2026-12-27). Each test failed before its fix."""
from datetime import date, datetime, timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from rescue import agent, tasks
from rescue.models import Conversation, Message, TmsAccount
from rescue.nlp import detect_language, parse

from .test_agent import MONDAY, NO_LLM, FakeTms
from .test_models import make_ndr


class ReviewFixesTest(TestCase):
    def setUp(self):
        self.tms = FakeTms()
        self.conv = Conversation.objects.create(ndr=make_ndr(TmsAccount.objects.create(api_key="k")))
        agent.start(self.conv)

    def say(self, text):
        return agent.handle(self.conv, text, self.tms, today=MONDAY, classify=NO_LLM)

    def test_negated_confirmation_never_books(self):
        for refusal in ("that is not correct", "not ok", "no, that's not right", "sahi nahi hai", "சரி இல்லை"):
            self.say("tomorrow evening")
            self.assertEqual(self.conv.state, Conversation.State.CONFIRMING)
            self.say(refusal)
            self.assertEqual(self.tms.writes, [], refusal)

    def test_negated_slot_skipped(self):
        self.assertEqual(parse("Tomorrow, not morning, evening please", MONDAY).slot, "evening")
        self.assertEqual(parse("evening, not morning", MONDAY).slot, "evening")
        self.assertEqual(parse("subah nahi, shaam ko", MONDAY).slot, "evening")
        self.assertEqual(parse("kal subah bhejna", MONDAY).slot, "morning")

    def test_started_slot_today_rejected(self):
        noon = timezone.make_aware(datetime(2026, 12, 28, 13, 0))
        self.assertTrue(agent.slot_passed(date(2026, 12, 28), "morning", now=noon))
        self.assertFalse(agent.slot_passed(date(2026, 12, 28), "evening", now=noon))
        self.assertFalse(agent.slot_passed(date(2026, 12, 29), "morning", now=noon))

    def test_hinglish_chat_stays_hinglish(self):
        self.assertEqual(detect_language("online pay kar dunga"), "hinglish")
        self.assertEqual(detect_language("online pay karunga", current="hinglish"), "hinglish")
        self.assertEqual(detect_language("I will pay online"), "en")

    def test_change_after_done_goes_to_ops(self):
        self.say("tomorrow evening")
        self.say("yes")
        reply = self.say("actually deliver day after tomorrow morning")
        self.assertEqual(self.conv.state, Conversation.State.HANDED_TO_OPS)
        self.assertIn("delivery team will contact", reply[0])
        self.assertEqual(len(self.tms.writes), 1)  # never a second booking

    def test_unclear_hint_is_short_not_the_greeting(self):
        conv = Conversation.objects.create(ndr=make_ndr(self.conv.ndr.account, "N2", reason_code="COD_NOT_READY"))
        agent.start(conv)
        reply = agent.handle(conv, "hmm", self.tms, today=MONDAY, classify=NO_LLM)[0]
        self.assertNotIn("this is Dellivery", reply)

    def test_crashed_message_is_requeued_and_handled_once(self):
        message = Message.objects.create(conversation=self.conv, sender="customer", text="tomorrow evening")
        Message.objects.filter(pk=message.pk).update(created_at=timezone.now() - timedelta(minutes=3))
        with mock.patch.object(tasks.process_message, "delay") as delay:
            tasks.requeue_stuck_messages()
        delay.assert_called_once_with(message.id)
        tasks.run_turn(self.conv.id, message_id=message.id, client=self.tms, classify=NO_LLM)
        self.assertEqual(tasks.run_turn(self.conv.id, message_id=message.id, client=self.tms, classify=NO_LLM), [])
        message.refresh_from_db()
        self.assertIsNotNone(message.handled_at)
        with mock.patch.object(tasks.process_message, "delay") as delay:
            tasks.requeue_stuck_messages()
        delay.assert_not_called()
