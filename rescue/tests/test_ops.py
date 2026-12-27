"""Ops console and customer page."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from rescue.models import Conversation, Message, OptOut, TmsAccount, phone_hash

from .test_models import make_ndr


class OpsConsoleTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ndr = make_ndr(TmsAccount.objects.create(api_key="k"))
        self.conv = Conversation.objects.create(ndr=self.ndr, state=Conversation.State.HANDED_TO_OPS)
        User.objects.create_user("asha", password="pw-123456", is_staff=True)
        User.objects.create_user("guest", password="pw-123456")

    def login(self, name="asha"):
        self.client.login(username=name, password="pw-123456")

    def act(self, **data):
        return self.client.post(f"/ops/c/{self.conv.pk}", data)

    def test_home_redirects_to_console(self):
        self.assertRedirects(self.client.get("/"), "/ops/", target_status_code=302)

    def test_staff_only(self):
        self.assertEqual(self.client.get("/ops/").status_code, 302)
        self.login("guest")
        self.assertEqual(self.client.get("/ops/").status_code, 302)
        self.login()
        for url in ("/ops/", f"/ops/c/{self.conv.pk}", "/ops/metrics"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_list_filters(self):
        self.login()
        self.assertContains(self.client.get("/ops/?state=handed_to_ops&q=AWB-"), self.ndr.awb)
        self.assertNotContains(self.client.get("/ops/?state=resolved"), self.ndr.awb)

    def test_phone_masked_in_console(self):
        self.login()
        page = self.client.get(f"/ops/c/{self.conv.pk}")
        self.assertNotContains(page, "9167021521")
        self.assertContains(page, "91******21")

    def test_take_over_reply_hand_back(self):
        self.login()
        self.act(action="send", text="too early")  # not taken over yet: ignored
        self.act(action="take_over")
        self.act(action="send", text="Hi, Asha from Dellivery here")
        self.conv.refresh_from_db()
        self.assertEqual((self.conv.state, self.conv.taken_over_by), ("taken_over", "asha"))
        self.assertEqual(list(Message.objects.values_list("sender", "text")),
                         [("ops", "Hi, Asha from Dellivery here")])
        self.act(action="hand_back")
        self.conv.refresh_from_db()
        self.assertEqual(self.conv.state, "asked")
        types = list(self.ndr.timeline.values_list("type", flat=True))
        self.assertEqual(types, ["taken_over", "ops_message", "handed_back_to_bot"])

    def test_ops_cannot_message_opted_out_customer(self):
        OptOut.objects.create(phone_hash=phone_hash(self.ndr.phone))
        self.login()
        self.act(action="take_over")
        self.act(action="send", text="hello")
        self.assertFalse(Message.objects.exists())

    def test_login_lockout(self):
        for _ in range(10):
            self.client.post("/ops/login", {"username": "asha", "password": "wrong"})
        r = self.client.post("/ops/login", {"username": "asha", "password": "pw-123456"})
        self.assertEqual(r.status_code, 429)

    def test_metrics_counts(self):
        Conversation.objects.filter(pk=self.conv.pk).update(state="taken_over", outcome_action="reattempt")
        self.login()
        self.assertContains(self.client.get("/ops/metrics"), "100%")


class ChatPageTest(TestCase):
    def test_page_and_headers(self):
        conv = Conversation.objects.create(ndr=make_ndr(TmsAccount.objects.create(api_key="k")))
        r = self.client.get(f"/c/{conv.token}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("script-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(r["Referrer-Policy"], "same-origin")
        self.assertNotContains(r, "<script>")  # no inline script: CSP can block all injected JS
        self.assertEqual(self.client.get("/c/not-a-token").status_code, 404)
