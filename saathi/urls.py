from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.http import HttpResponse
from django.urls import path
from django.views.generic import RedirectView

from rescue import api, ops

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", RedirectView.as_view(url="/ops/")),  # home page = ops console (login if needed)
    path("healthz", lambda request: HttpResponse("ok")),
    # customer
    path("c/<str:token>", ops.chat_page, name="chat"),
    path("api/chat/<str:token>", api.ChatView.as_view()),
    path("api/chat/<str:token>/messages", api.ChatMessageView.as_view()),
    # ops console
    path("ops/", ops.conversation_list, name="ops_list"),
    path("ops/c/<int:pk>", ops.conversation_detail, name="ops_conversation"),
    path("ops/metrics", ops.metrics, name="ops_metrics"),
    path("ops/login", ops.OpsLogin.as_view(), name="ops_login"),
    path("ops/logout", LogoutView.as_view(next_page="/ops/login"), name="ops_logout"),
    # hackathon eval hooks (404 unless EVAL_HOOKS=1)
    path("api/eval/conversations", api.EvalStartView.as_view()),
    path("api/eval/conversations/<str:conversation_id>/messages", api.EvalMessageView.as_view()),
]
