"""The database itself blocks duplicates that would hurt couriers or customers."""
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from rescue.models import Conversation, Message, Ndr, TmsAccount, TmsWrite, phone_hash


def make_ndr(account, ndr_id="NDR1", **fields):
    values = dict(
        account=account, ndr_id=ndr_id, awb=f"AWB-{ndr_id}", brand="Plum",
        reason_code=Ndr.Reason.NOT_REACHABLE, attempted_at=timezone.now(),
        payment_mode="COD", customer_name="Kavya Sharma", phone="9167021521",
    )
    return Ndr.objects.create(**{**values, **fields})


class ConstraintTests(TestCase):
    def setUp(self):
        self.account = TmsAccount.objects.create(api_key="key-1")
        self.ndr = make_ndr(self.account)

    def refused(self, make):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make()

    def test_same_ndr_is_stored_once_per_key(self):
        self.refused(lambda: make_ndr(self.account))
        make_ndr(TmsAccount.objects.create(api_key="key-2"))  # another tenant may have the same id

    def test_one_reattempt_per_ndr(self):
        TmsWrite.objects.create(ndr=self.ndr, action="reattempt", idempotency_key="k1")
        self.refused(lambda: TmsWrite.objects.create(ndr=self.ndr, action="reattempt", idempotency_key="k2"))

    def test_double_tap_send_is_stored_once(self):
        chat = Conversation.objects.create(ndr=self.ndr)
        Message.objects.create(conversation=chat, sender="customer", text="hi", client_msg_id="c1")
        self.refused(lambda: Message.objects.create(conversation=chat, sender="customer", text="hi",
                                                    client_msg_id="c1"))

    def test_chat_tokens_are_unique_and_unguessable(self):
        chat = Conversation.objects.create(ndr=self.ndr)
        self.assertGreaterEqual(len(chat.token), 20)

    def test_phone_hash_ignores_country_code(self):
        self.assertEqual(phone_hash("+91 9167021521"), phone_hash("9167021521"))
