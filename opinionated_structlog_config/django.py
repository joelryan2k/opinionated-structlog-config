import typing

from django.core.exceptions import ImproperlyConfigured

from .common import common_configure_structlog, build_formatter

AUTHENTICATION_MIDDLEWARE = "django.contrib.auth.middleware.AuthenticationMiddleware"


def configure_django_for_structlog(middleware: list, config: typing.Union[dict, None] = None):
    """Insert the request and access log middleware right after
    AuthenticationMiddleware (the access log needs request.user) and return LOGGING.

    The access log reads settings.OPINIONATED_STRUCTLOG_CONFIG["ACCESS_LOG"]:
    - USER_FIELDS: dotted path to fn(request) -> usr dict, {} when anonymous
    - AUDIT_FILTER: dotted path to fn(request, response) -> bool
    """
    if AUTHENTICATION_MIDDLEWARE not in middleware:
        raise ImproperlyConfigured(
            f"opinionated_structlog_config needs {AUTHENTICATION_MIDDLEWARE} in MIDDLEWARE"
        )
    after_auth = middleware.index(AUTHENTICATION_MIDDLEWARE) + 1
    middleware[after_auth:after_auth] = [
        "opinionated_structlog_config.access_log.StructlogRequestMiddleware",
        "opinionated_structlog_config.access_log.access_log_middleware",
    ]

    common_configure_structlog(config or {})

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "console_formatter": build_formatter()
        },
        "handlers": {
            "console": {
                "level": "DEBUG",
                "formatter": "console_formatter",
                "class": "logging.StreamHandler",
            },
        },
        "root": {
            "handlers": ["console"],
            "level": "INFO",
        },
    }
