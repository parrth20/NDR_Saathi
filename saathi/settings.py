"""Django settings. Every secret and per-server value comes from environment variables (.env)."""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]  # fail fast if missing
DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")

# Behind nginx: trust its "this was HTTPS" header; cookies over HTTPS only on the server.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [f"https://{host}" for host in ALLOWED_HOSTS]
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
# nginx redirects HTTP to HTTPS and sends HSTS (nginx/ndr.conf), so Django doesn't repeat it.
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rescue",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # serves /static/ from gunicorn
    "rescue.middleware.security_headers",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "saathi.urls"
WSGI_APPLICATION = "saathi.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ.get("POSTGRES_HOST", "db"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

LANGUAGE_CODE = "en-us"
USE_I18N = True
USE_TZ = True  # stored in UTC, shown and reasoned about in TIME_ZONE

# ---- Region / business rules: India by default, every value changeable from .env ----
def env_list(name, default):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


TIME_ZONE = os.environ.get("APP_TIME_ZONE", "Asia/Kolkata")  # delivery days are counted here
CURRENCY = os.environ.get("APP_CURRENCY", "INR")
LANGUAGES_SUPPORTED = env_list("APP_LANGUAGES", "en,hinglish,hi,ta")
DEFAULT_LANGUAGE = os.environ.get("APP_DEFAULT_LANGUAGE", "en")
PINCODE_DIGITS = int(os.environ.get("APP_PINCODE_DIGITS", "6"))
REATTEMPT_MAX_DAYS_AHEAD = int(os.environ.get("APP_REATTEMPT_MAX_DAYS_AHEAD", "3"))
NO_DELIVERY_WEEKDAYS = [int(d) for d in env_list("APP_NO_DELIVERY_WEEKDAYS", "6")]  # Mon=0 ... Sun=6
DELIVERY_SLOTS = env_list("APP_DELIVERY_SLOTS", "morning,afternoon,evening")
# Hour each slot starts (local time). A slot that has started can't be booked for today.
SLOT_START_HOURS = {k: int(v) for k, v in (pair.split(":") for pair in
                    env_list("APP_SLOT_START_HOURS", "morning:9,afternoon:12,evening:16"))}
REMINDER_AFTER_MIN = int(os.environ.get("APP_REMINDER_AFTER_MIN", "30"))  # silence before the one reminder
HANDOFF_AFTER_MIN = int(os.environ.get("APP_HANDOFF_AFTER_MIN", "120"))  # silence after it -> ops desk
OPS_CONTACT = os.environ.get("APP_OPS_CONTACT", "Dellivery support")  # shown when we hand over

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
LOGIN_URL = "/ops/login"
LOGIN_REDIRECT_URL = "/ops/"
SESSION_COOKIE_AGE = 12 * 60 * 60  # ops sessions last one shift
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Queues (Celery on Redis). Three queues, see README and rescue/tasks.py:
#   ndr_jobs      Watcher: poll the TMS for new NDRs, nudge silent chats
#   message_jobs  Transformer: one customer message -> agent -> reply
#   write_jobs    Writer: retry outbox rows the TMS did not confirm
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True  # a job is removed from the queue only after it finished
CELERY_WORKER_PREFETCH_MULTIPLIER = 1  # slow TMS calls: don't hoard jobs on one worker
CELERY_TASK_ROUTES = {
    "rescue.tasks.poll_tms": {"queue": "ndr_jobs"},
    "rescue.tasks.nudge_silent_chats": {"queue": "ndr_jobs"},
    "rescue.tasks.process_message": {"queue": "message_jobs"},
    "rescue.tasks.requeue_stuck_messages": {"queue": "message_jobs"},
    "rescue.tasks.retry_writes": {"queue": "write_jobs"},
}
POLL_EVERY_S = int(os.environ.get("APP_POLL_EVERY_S", "60"))
CELERY_BEAT_SCHEDULE = {
    "poll-tms": {"task": "rescue.tasks.poll_tms", "schedule": POLL_EVERY_S},
    "nudge-silent-chats": {"task": "rescue.tasks.nudge_silent_chats", "schedule": 60},
    "retry-writes": {"task": "rescue.tasks.retry_writes", "schedule": 60},
    "requeue-stuck-messages": {"task": "rescue.tasks.requeue_stuck_messages", "schedule": 60},
}

# Shared cache in Redis (its own DB, away from the queues): API rate limits and job locks
# work across all containers. Tests use a private in-memory cache so they never touch it.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                      "LOCATION": os.environ.get("CACHE_URL", "redis://redis:6379/1")}}
if sys.argv[1:2] == ["test"]:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    # Tests run without collectstatic (no hashed manifest needed).
    STORAGES = {**STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "chat": os.environ.get("APP_CHAT_RATE", "20/min"),  # per IP: stops message floods
        "chat_read": os.environ.get("APP_CHAT_READ_RATE", "60/min"),  # the page polls every 4 s
        "eval": os.environ.get("APP_EVAL_RATE", "600/min"),
    },
    "UNAUTHENTICATED_USER": None,
    # Behind nginx: take the client IP from X-Forwarded-For (1 proxy), not nginx's own IP.
    "NUM_PROXIES": int(os.environ.get("APP_NUM_PROXIES", "1")),
}

# Dellivery TMS
TMS_BASE_URL = os.environ.get("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
TMS_RATE_PER_MIN = int(os.environ.get("TMS_RATE_PER_MIN", "30"))
TMS_DEV_API_KEY = os.environ.get("TMS_DEV_API_KEY", "")  # sandbox key for local checks; never committed
# Keys the Watcher polls for new NDRs (comma separated). Eval-hook keys are not polled.
TMS_POLL_API_KEYS = env_list("TMS_POLL_API_KEYS", "")

# LLM, only for messages the rules cannot understand. Optional: with no key the agent runs on
# rules alone. Only masked text is sent (no name, phone, address, pincode).
#   groq       free tier (default)      GROQ_API_KEY
#   anthropic  Claude Haiku (paid)      ANTHROPIC_API_KEY
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "groq")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")  # the SDK reads it from the env
LLM_MODEL = os.environ.get("LLM_MODEL") or (
    "llama-3.1-8b-instant" if LLM_PROVIDER == "groq" else "claude-haiku-5-5")
LLM_USD_PER_MTOK_IN = float(os.environ.get("LLM_USD_PER_MTOK_IN", "0.10"))
LLM_USD_PER_MTOK_OUT = float(os.environ.get("LLM_USD_PER_MTOK_OUT", "0.50"))
USD_TO_INR = float(os.environ.get("USD_TO_INR", "88"))  # for cost per rescued shipment

# Hackathon test hooks (/api/eval/...) exist only when this is 1.
EVAL_HOOKS = os.environ.get("EVAL_HOOKS") == "1"
