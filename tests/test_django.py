"""Django entry point, including real requests through the middleware."""

import json
import uuid

import pytest
import sentry_sdk
import structlog
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.wsgi import get_wsgi_application
from django.http import HttpResponse
from django.test import RequestFactory, override_settings
from django_structlog.middlewares import request as request_middleware
from sentry_sdk.transport import Transport

import opinionated_structlog_config.django as osc_django
from opinionated_structlog_config.access_log import access_log_middleware

AUTH = "django.contrib.auth.middleware.AuthenticationMiddleware"


def test_configure_inserts_middleware_after_auth_and_returns_logging():
    middleware = ["a.Before", AUTH, "a.After"]

    logging_dict = osc_django.configure_django_for_structlog(middleware)

    assert middleware == [
        "a.Before",
        AUTH,
        "opinionated_structlog_config.access_log.StructlogRequestMiddleware",
        "opinionated_structlog_config.access_log.access_log_middleware",
        "a.After",
    ]
    assert logging_dict["version"] == 1
    assert logging_dict["root"]["handlers"] == ["console"]
    assert structlog.is_configured()


def test_configure_requires_authentication_middleware():
    with pytest.raises(ImproperlyConfigured):
        osc_django.configure_django_for_structlog(["a.Other"])


def test_configure_passes_config_through_to_sentry(monkeypatch):
    called = {}
    monkeypatch.setattr(
        osc_django, "common_configure_structlog", lambda c: called.update(config=c)
    )

    config = {"SENTRY": {"DSN": "https://x@example.sentry.io/1"}}
    osc_django.configure_django_for_structlog([AUTH], config=config)

    assert called["config"] is config


def _access_line(cap):
    return next(r for r in cap.json_records() if r["event"] == "request")


@pytest.mark.django_db
def test_authenticated_request_is_audited(client, capture, django_user_model):
    user = django_user_model.objects.create_user(username="agent")
    client.force_login(user)
    cap = capture()

    assert client.get("/").status_code == 200

    records = cap.json_records()
    line = _access_line(cap)
    assert line["audit"] is True
    assert line["usr"] == {"id": user.pk, "name": "agent"}
    assert line["http"] == {"method": "GET", "route": "", "status_code": 200}
    assert line["duration"] > 0
    view_line = next(r for r in records if r["event"] == "hello_from_view")
    assert view_line["usr"] == line["usr"]
    assert view_line["request_id"] == line["request_id"]
    assert line["network"] == {"client": {"ip": "127.0.0.1"}}
    assert "ip" not in line
    assert "user_id" not in view_line
    assert not {"request_started", "request_finished"} & {r["event"] for r in records}


def test_anonymous_request_is_logged_but_not_audited(client, capture):
    cap = capture()

    client.get("/")

    line = _access_line(cap)
    assert line["audit"] is False
    assert "usr" not in line


@pytest.mark.django_db
def test_default_filter_skips_health(client, capture, django_user_model):
    client.force_login(django_user_model.objects.create_user(username="agent"))
    cap = capture()

    client.get("/health/")

    assert _access_line(cap)["audit"] is False


def custom_user_fields(request):
    return {"id": 7, "name": "real", "impersonated_id": 9}


def never_audit(request, response):
    return False


def broken_filter(request, response):
    raise ValueError


def _run(capture, view=lambda r: HttpResponse(), user=None, **access_log):
    cap = capture()
    request = RequestFactory().get("/x/")
    request.user = user or AnonymousUser()
    with override_settings(OPINIONATED_STRUCTLOG_CONFIG={"ACCESS_LOG": access_log}):
        access_log_middleware(view)(request)
    return _access_line(cap)


def test_user_fields_hook(capture):
    line = _run(capture, USER_FIELDS="tests.test_django.custom_user_fields")

    assert line["usr"] == {"id": 7, "name": "real", "impersonated_id": 9}
    assert line["audit"] is True


def test_audit_filter_hook(capture):
    line = _run(
        capture,
        USER_FIELDS="tests.test_django.custom_user_fields",
        AUDIT_FILTER="tests.test_django.never_audit",
    )

    assert line["audit"] is False


def test_failing_audit_filter_keeps_line_audited(capture):
    line = _run(
        capture,
        USER_FIELDS="tests.test_django.custom_user_fields",
        AUDIT_FILTER="tests.test_django.broken_filter",
    )

    assert line["audit"] is True


@pytest.mark.django_db
def test_logout_is_attributed_to_user_logging_out(capture, django_user_model):
    """The user is anonymous after the view, so the start-of-request user is used."""
    from django.contrib.auth import logout
    from django.contrib.sessions.backends.db import SessionStore

    user = django_user_model.objects.create_user(username="agent")
    request = RequestFactory().post("/logout/")
    request.user = user
    request.session = SessionStore()
    cap = capture()

    access_log_middleware(lambda r: (logout(r), HttpResponse())[1])(request)

    assert _access_line(cap)["usr"]["id"] == user.pk


@pytest.mark.django_db
def test_user_at_end_of_request_wins(capture, django_user_model):
    """Logging in as someone else is attributed to the new user."""
    before = django_user_model.objects.create_user(username="before")
    after = django_user_model.objects.create_user(username="after")

    def view(request):
        request.user = after
        return HttpResponse()

    line = _run(capture, view=view, user=before)

    assert line["usr"]["id"] == after.pk


def test_5xx_request_finished_is_kept(capture):
    cap = capture()
    log = structlog.get_logger("django_structlog.middlewares.request")

    log.info("request_started")
    log.info("request_finished")
    log.error("request_finished")

    assert [(r["event"], r["level"]) for r in cap.json_records()] == [
        ("request_finished", "error")
    ]


def test_security_event_failure_logs_warning(capture):
    from opinionated_structlog_config.security import security_event

    cap = capture()
    security_event("login", "failure", usr={"name": "agent"})

    (line,) = cap.json_records()
    assert line["level"] == "warning"
    assert line["log_stream"] == "security"
    assert line["audit"] is True
    assert line["evt"] == {"outcome": "failure"}


@pytest.fixture
def sentry_events(monkeypatch):
    """Config for a real Sentry client, plus the events it would have sent."""
    events, envelopes = [], []

    class Capture(Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope.serialize().decode())
            event = envelope.get_event()
            if event:
                events.append(event)

    # Earlier tests leave this module-level logger cached without Sentry.
    monkeypatch.setattr(
        request_middleware, "logger", structlog.getLogger(request_middleware.__name__)
    )

    options = {"transport": Capture(), "traces_sample_rate": 1.0}
    yield {"SENTRY": {"DSN": "https://x@example.invalid/1", "OPTIONS": options}}, events, envelopes
    sentry_sdk.get_global_scope().set_client(None)
    sentry_sdk.set_user(None)


@pytest.mark.django_db
def test_sentry_events_carry_user_id_but_no_query_string_name_or_ip(
    client, capture, django_user_model, sentry_events
):
    config, events, envelopes = sentry_events
    user = django_user_model.objects.create_user(username="SECRETUSER")
    client.force_login(user)
    cap = capture(config)

    # The real WSGI app, not the test client, so Sentry sees the request.
    environ = RequestFactory().post("/boom/?loan=SECRETQUERY", REMOTE_ADDR="203.0.113.7").environ
    environ["HTTP_COOKIE"] = client.cookies.output(header="", sep=";").strip()
    response = get_wsgi_application()(environ, lambda *args: None)
    response.close()
    sentry_sdk.flush()

    sent = "".join(envelopes)
    assert '"type":"transaction"' in sent or '"type":"span"' in sent
    assert "request_failed" in sent and "before_boom" in sent
    assert "POST /boom/" in sent
    for secret in ("SECRETQUERY", "203.0.113.7", "'usr'", '"usr"', "SECRETUSER"):
        assert secret not in sent, secret

    assert [e["user"] for e in events] == [{"id": str(user.pk)}] * len(events)

    # The log output itself is unchanged.
    failed = next(r for r in cap.json_records() if r["event"] == "request_failed")
    assert failed["request"] == "POST /boom/?loan=SECRETQUERY"
    assert failed["usr"]["name"] == "SECRETUSER"
    assert failed["network"] == {"client": {"ip": "203.0.113.7"}}


def uuid_user_fields(request):
    return {"id": uuid.UUID(int=5)}


def test_sentry_user_id_is_a_plain_string(capture):
    _run(capture, USER_FIELDS="tests.test_django.uuid_user_fields")

    assert sentry_sdk.get_isolation_scope()._user == {"id": str(uuid.UUID(int=5))}
    sentry_sdk.set_user(None)


def test_sentry_user_does_not_carry_into_the_next_request(capture):
    sentry_sdk.set_user({"id": "previous"})

    _run(capture)

    assert sentry_sdk.get_isolation_scope()._user is None


@pytest.mark.parametrize("network", ["mainnet", 5])
def test_network_field_that_is_not_a_dict_is_left_alone(capture, sentry_events, network):
    config, events, _ = sentry_events
    cap = capture(config)

    structlog.get_logger("tests.network").error("chain", network=network, ip="203.0.113.7")

    assert cap.json_records()[0]["network"] == network
    assert events[0]["contexts"]["structlog"]["network"] == network
    assert "ip" not in events[0]["contexts"]["structlog"]
