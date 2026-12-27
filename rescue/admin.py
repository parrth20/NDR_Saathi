from django.contrib import admin

from .models import Conversation, Ndr, TimelineEvent, TmsWrite

admin.site.register(Ndr)
admin.site.register(Conversation)
admin.site.register(TmsWrite)
admin.site.register(TimelineEvent)
