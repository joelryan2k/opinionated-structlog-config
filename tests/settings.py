"""Minimal Django settings so the Django/request tests can run."""

SECRET_KEY = "test-secret-key"

DEBUG = True

ALLOWED_HOSTS = ["testserver", "localhost"]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django_structlog",
]

# The order configure_django_for_structlog produces; the config tests exercise
# the insertion on their own lists.
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "opinionated_structlog_config.access_log.StructlogRequestMiddleware",
    "opinionated_structlog_config.access_log.access_log_middleware",
]

ROOT_URLCONF = "tests.urls"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

USE_TZ = True

# Consumed by celery.py's setup_logging receiver.
OPINIONATED_STRUCTLOG_CONFIG = {}
