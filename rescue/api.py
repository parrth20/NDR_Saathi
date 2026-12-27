"""Listener: the HTTP side. Customer chat endpoints + the hackathon eval hooks.

Customer chat (the token in the link is the only key: 22 random characters, unguessable):
    GET  /api/chat/<token>            messages so far
    POST /api/chat/<token>/messages   {"text", "client_msg_id"} -> 202, handled on message_jobs

Eval hooks (exist only when EVAL_HOOKS=1; shapes fixed by the brief):
    POST /api/eval/conversations                {"awb", "tms_api_key"}
         -> {"conversation_id", "messages": [{"text"}]}
    POST /api/eval/conversations/<id>/messages  {"text"}
         -> {"messages": [{"text"}]}  returned only after acting, TMS write-back included
"""
from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import tasks
from .ingest import upsert_ndr
from .models import Conversation, Message, TmsAccount
from .nlp import MAX_CHARS
from .tms import TmsError, TmsUnavailable


class MessageIn(serializers.Serializer):
    text = serializers.CharField(max_length=MAX_CHARS * 4, trim_whitespace=True)  # agent cuts at MAX_CHARS
    client_msg_id = serializers.CharField(max_length=64, required=False, allow_blank=False)


class EvalStart(serializers.Serializer):
    awb = serializers.RegexField(r"^[A-Za-z0-9-]{4,40}$")
    tms_api_key = serializers.CharField(max_length=200)


def texts(messages):
    return [{"text": m.text} for m in messages]


class ChatView(APIView):
    throttle_scope = "chat_read"

    def get(self, request, token):
        conv = get_object_or_404(Conversation, token=token)
        return Response({
            "messages": [{"sender": m.sender, "text": m.text, "at": m.created_at}
                         for m in conv.messages.all()],
        })


class ChatMessageView(APIView):
    throttle_scope = "chat"

    def post(self, request, token):
        conv = get_object_or_404(Conversation, token=token)
        data = MessageIn(data=request.data)
        data.is_valid(raise_exception=True)
        # Save first, so the customer sees their message at once and a worker crash can't lose it.
        try:
            with transaction.atomic():  # savepoint: a duplicate must not break the request's transaction
                message = Message.objects.create(
                    conversation=conv, sender=Message.Sender.CUSTOMER,
                    text=data.validated_data["text"][:MAX_CHARS],
                    client_msg_id=data.validated_data.get("client_msg_id"))
        except IntegrityError:
            return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)  # double tap
        tasks.process_message.delay(message.id)
        return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)


class EvalHookMixin:
    throttle_scope = "eval"

    def initial(self, request, *args, **kwargs):
        if not settings.EVAL_HOOKS:
            raise Http404  # hooks don't exist in production
        super().initial(request, *args, **kwargs)


class EvalStartView(EvalHookMixin, APIView):
    def post(self, request):
        data = EvalStart(data=request.data)
        data.is_valid(raise_exception=True)
        awb, key = data.validated_data["awb"], data.validated_data["tms_api_key"]
        account, _ = TmsAccount.objects.get_or_create(api_key=key)
        try:
            record = tasks.client_for(account).get_ndr(awb)
        except TmsError as e:
            return Response({"error": e.code}, status=e.status if 400 <= e.status < 500 else 502)
        except TmsUnavailable:
            return Response({"error": "TMS_UNAVAILABLE"}, status=503)
        if not record:
            return Response({"error": "NDR_NOT_FOUND"}, status=404)
        ndr, _ = upsert_ndr(account, record)
        conv, _ = tasks.open_conversation(ndr)
        agent_messages = conv.messages.filter(sender=Message.Sender.AGENT)
        return Response({"conversation_id": conv.token, "messages": texts(agent_messages)},
                        status=status.HTTP_201_CREATED)


class EvalMessageView(EvalHookMixin, APIView):
    def post(self, request, conversation_id):
        conv = get_object_or_404(Conversation, token=conversation_id)
        data = MessageIn(data=request.data)
        data.is_valid(raise_exception=True)
        replies = tasks.run_turn(conv.id, data.validated_data["text"],
                                 data.validated_data.get("client_msg_id"))
        return Response({"messages": [{"text": t} for t in replies]})
