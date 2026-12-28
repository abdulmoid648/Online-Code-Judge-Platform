import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("SECRET_KEY", "unsafe-dev-only")
DEBUG = os.getenv("DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,web").split(",")
if not DEBUG and SECRET_KEY in {"unsafe-dev-only", "local-demo-key-change-before-deployment"}:
    raise ImproperlyConfigured("SECRET_KEY must be set when DEBUG is False.")

INSTALLED_APPS = [
    "accounts.admin_config.RoleAwareAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts.apps.AccountsConfig",
    "problems.apps.ProblemsConfig",
    "judge.apps.JudgeConfig",
    "assessments.apps.AssessmentsConfig",
    "submissions.apps.SubmissionsConfig",
    "aijudge.apps.AijudgeConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.security.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "config.middleware.FriendlyErrorMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "config" / "templates"],  # site-wide pages: 400, 403, 404, 500, CSRF failure
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.security.csp_nonce",
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "judge"),
        "USER": os.getenv("POSTGRES_USER", "judge"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "local-demo-only"),
        "HOST": os.getenv("POSTGRES_HOST", "db"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Times are stored in UTC; forms and pages use this zone. Without it Django defaults to America/Chicago.
TIME_ZONE = os.getenv("TIME_ZONE", "Asia/Karachi")
USE_TZ = True
STATIC_URL = "static/"
TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
# Tests run tasks inline so they need no worker; the running stack always uses the queue.
CELERY_TASK_ALWAYS_EAGER = TESTING
CELERY_TASK_EAGER_PROPAGATES = TESTING

# Sandbox runner: the only service that executes code. Empty URL means publishing fails closed.
RUNNER_URL = os.getenv("RUNNER_URL", "")
RUNNER_TOKEN = os.getenv("RUNNER_TOKEN", "")
RUNNER_TIMEOUT_S = int(os.getenv("RUNNER_TIMEOUT_S", "300"))

RUNS_PER_MINUTE = int(os.getenv("RUNS_PER_MINUTE", "10"))

# AI judge: any OpenAI-compatible endpoint. The default is the optional Ollama service
# (docker compose --profile ai up). With AI_ENABLED=False submissions are scored on tests only.
AI_ENABLED = os.getenv("AI_ENABLED", "False").lower() == "true" and not TESTING
AI_BASE_URL = os.getenv("AI_BASE_URL", "http://ollama:11434/v1")
AI_MODEL = os.getenv("AI_MODEL", "qwen2.5-coder:1.5b")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_TIMEOUT_S = int(os.getenv("AI_TIMEOUT_S", "60"))
AI_JUDGE_PROMPT_VERSION = os.getenv("AI_JUDGE_PROMPT_VERSION", "v3")
CELERY_BEAT_SCHEDULE = {
    # Deadline auto-submit backstop: finalizes expired attempts even when no browser is open.
    "sweep-expired-attempts": {"task": "submissions.tasks.sweep_expired_attempts", "schedule": 60.0},
    "requeue-stuck-submissions": {"task": "submissions.tasks.requeue_stuck_submissions", "schedule": 300.0},
}
EMAIL_HOST = os.getenv("EMAIL_HOST", "mailpit")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "1025"))
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "noreply@judge.local")
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
# Behind HTTPS in production: set SECURE_HSTS_SECONDS (for example 31536000) and SECURE_SSL_REDIRECT=True.
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "False").lower() == "true"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if SECURE_SSL_REDIRECT else None

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.getenv("CACHE_URL", "redis://redis:6379/1"),
    }
}

AUTHENTICATION_BACKENDS = ["accounts.backends.VerifiedEmailBackend"]

# Structured logs to stdout (Docker collects them): JSON lines by default, plain text with LOG_FORMAT=text.
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "config.logging.JsonFormatter"},
        "text": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        # Tests expect many 403s and 404s; printing each would bury real failures. assertLogs still sees them.
        "console": {"class": "logging.NullHandler"} if TESTING else {
            "class": "logging.StreamHandler",
            "formatter": "text" if os.getenv("LOG_FORMAT", "json") == "text" else "json"},
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        # Every unhandled error and every 4xx/5xx response, with its status code.
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "celery": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}
