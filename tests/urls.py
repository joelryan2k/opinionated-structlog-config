"""URLconf for the live-request Django test."""

import structlog
from django.http import HttpResponse
from django.urls import path


def index(request):
    # Uses a logger fetched at call time so it picks up the per-test config.
    structlog.get_logger("tests.view").info("hello_from_view")
    return HttpResponse("ok")


def boom(request):
    # A breadcrumb, then an error: both go through SentryProcessor.
    log = structlog.get_logger("tests.view")
    log.info("before_boom", request=f"GET {request.get_full_path()}", usr={"name": request.user.get_username()})
    raise ValueError("boom")


urlpatterns = [
    path("boom/", boom),
    path("", index),
    path("health/", index),
]
