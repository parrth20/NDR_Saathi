"""Celery app. Workers: celery -A saathi worker -Q ndr_jobs,message_jobs,write_jobs"""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "saathi.settings")
app = Celery("saathi")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
