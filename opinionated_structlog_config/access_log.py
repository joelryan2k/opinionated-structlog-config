"""Per-request access log.

Lines carry ``log_stream="access"`` and ``audit`` so log routing (e.g. a
Datadog index filter) can keep audit lines long-term. Field names follow Datadog
standard attributes: ``usr.*``, ``http.*``, ``duration`` in nanoseconds.
"""

import time

import structlog
from django.conf import settings
from django.utils.module_loading import import_string
from django_structlog.middlewares import RequestMiddleware

access_logger = structlog.get_logger("access")

NOT_AUDITED_PREFIXES = ("/health/", "/static/")


def default_user_fields(request):
    """The ``usr`` fields for the request's user.

    A replacement (ACCESS_LOG.USER_FIELDS) must return {} for anonymous requests:
    an empty result is what marks the request as not audited.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"id": user.pk, "name": user.get_username()}


def default_audit_filter(request, response):
    """Whether a logged-in user's request is audited (ACCESS_LOG.AUDIT_FILTER).

    Only called when user fields are non-empty; anonymous requests are never audited.
    """
    return not request.path.startswith(NOT_AUDITED_PREFIXES)


# Other URL kwargs (share tokens, codes, free-text paths) may be sensitive.
def _id_kwargs(kwargs):
    return {
        k: v
        for k, v in kwargs.items()
        if k == "pk" or k.endswith(("_id", "_pk", "guid"))
    }


class StructlogRequestMiddleware(RequestMiddleware):
    """django-structlog's middleware without ``user_id``: ``usr`` is bound by the
    access log middleware through the user-fields hook instead."""

    @staticmethod
    def bind_user_id(request):
        pass


def _set_sentry_user(usr):
    """Tell Sentry who the user is, by ID only. Clears the user if there's no ID."""
    try:
        import sentry_sdk
    except ImportError:  # the sentry extra is optional
        return
    sentry_sdk.set_user({"id": str(usr["id"])} if "id" in usr else None)


def access_log_middleware(get_response):
    config = getattr(settings, "OPINIONATED_STRUCTLOG_CONFIG", {}).get("ACCESS_LOG", {})
    user_fields = import_string(
        config.get("USER_FIELDS", "opinionated_structlog_config.access_log.default_user_fields")
    )
    audit_filter = import_string(
        config.get("AUDIT_FILTER", "opinionated_structlog_config.access_log.default_audit_filter")
    )

    def middleware(request):
        start = time.perf_counter_ns()
        # Don't rely on Sentry's integrations to isolate requests from each other.
        _set_sentry_user({})
        try:
            # Read before the view too: logout leaves the request anonymous.
            usr = user_fields(request)
            if usr:
                structlog.contextvars.bind_contextvars(usr=usr)
                _set_sentry_user(usr)
        except Exception:
            usr = {}
            access_logger.exception("access_log_user_failed", log_stream="access")
        response = get_response(request)
        try:
            # Whoever is logged in at the end (logins); for logouts, at the start.
            usr = user_fields(request) or usr
            if usr:  # don't clear a user the view set itself
                _set_sentry_user(usr)
            try:
                audit = bool(usr) and audit_filter(request, response)
            except Exception:
                audit = bool(usr)
                access_logger.exception("audit_filter_failed", log_stream="access")
            match = request.resolver_match
            access_logger.info(
                "request",
                log_stream="access",
                audit=audit,
                duration=time.perf_counter_ns() - start,
                http={
                    "method": request.method,
                    "route": match.route if match else None,
                    "status_code": response.status_code,
                },
                view_kwargs=_id_kwargs(match.kwargs) if match else None,
                **({"usr": usr} if usr else {}),
            )
        except Exception:
            access_logger.exception("access_log_failed", log_stream="access")
        return response

    return middleware
