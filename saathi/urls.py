from django.contrib import admin
from django.http import HttpResponse
from django.urls import path

from rescue import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("healthz", lambda request: HttpResponse("ok")),
    path("api/chat/<str:token>", api.ChatView.as_view()),
    path("api/chat/<str:token>/messages", api.ChatMessageView.as_view()),
    path("api/eval/conversations", api.EvalStartView.as_view()),
    path("api/eval/conversations/<str:conversation_id>/messages", api.EvalMessageView.as_view()),
]
