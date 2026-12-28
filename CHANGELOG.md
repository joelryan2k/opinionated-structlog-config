# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-28

### Changed

- **BREAKING:** The `sentry` extra now requires sentry-sdk 3 (and
  `structlog-sentry>=2.3.0`). Self-hosted Sentry must be 26.4.2 or newer.
- **BREAKING:** Remove these from your `SENTRY` `OPTIONS`, or startup fails:
  - `include_local_variables`: use `data_collection={'stack_frame_variables': ...}`.
  - `profiles_sample_rate`: use `profile_session_sample_rate` and `profile_lifecycle`.
  - `send_default_pii`, `include_source_context` and anything else sentry-sdk 3
    removed: see Sentry's 2.x to 3.x migration guide.
- Every `data_collection` setting is now off, and `max_request_body_size` is
  `never`. Request bodies, headers and query strings are no longer sent. Source lines
  around stack frames are kept. Turn settings on one at a time with
  `OPTIONS['data_collection']`.
- Log fields attached to Sentry events and breadcrumbs no longer include `usr`,
  `ip`, `network.client` or the query string in `request`. Log output is unchanged.
  Other fields are still sent.
- The Django access log middleware sets the Sentry user to `{'id': usr['id']}` for
  logged-in requests.

## [1.0.1] - 2026-12-09

### Fixed

- The client address is logged as `network.client.ip` (Datadog's standard attribute,
  used for GeoIP and threat intel) instead of `ip`.

## [1.0.0] - 2026-12-09

### Added

- Per-request `access` log line (`log_stream`, `audit`, `usr.*`, `http.*`,
  `duration`, ID-only `view_kwargs`) and `usr` bound to every line in the request.
- `ACCESS_LOG.USER_FIELDS` and `ACCESS_LOG.AUDIT_FILTER` hooks in the config dict.
- `opinionated_structlog_config.security.security_event()` helper (`log_stream="security"`, `audit=True` by default).

### Changed

- **BREAKING:** `MIDDLEWARE` must contain `AuthenticationMiddleware`; the
  middleware is inserted after it instead of appended.
- **BREAKING:** `MIDDLEWARE` gets
  `opinionated_structlog_config.access_log.StructlogRequestMiddleware` instead of
  `django_structlog.middlewares.RequestMiddleware`; code that looks the latter up fails.
- **BREAKING:** `request_started` and non-error `request_finished` are no longer
  logged; use the `access` line. 5xx `request_finished` is still logged at error.
- **BREAKING:** `user_id` is no longer bound and `DJANGO_STRUCTLOG_USER_ID_FIELD`
  has no effect; use `usr.id`.

## [0.3.0] - 2026-08-04

### Changed

- **BREAKING:** Sentry is now initialised with `include_local_variables=False` by
  default, so local variables are no longer attached to stack frames sent to
  Sentry. If you rely on local variables in Sentry events, set
  `'OPTIONS': {'include_local_variables': True}` in your `SENTRY` config.

## [0.2.0] - 2026-07-27

### Changed

- **BREAKING:** Celery support now requires the `celery` extra. If you use the
  Celery integration (`opinionated_structlog_config.celery`), install
  `opinionated-structlog-config[celery]` — `celery.py` imports `celery` and
  `django_structlog.celery` at module level, and those are no longer pulled in
  by the base install.

### Added

- `celery` extra that installs `celery` and `django-structlog`.
- Test suite covering the plain, Django (including a live request through
  `RequestMiddleware`), and Celery entry points, plus rendered JSON output.

[2.0.0]: https://github.com/joelryan2k/opinionated-structlog-config/releases/tag/v2.0.0
[0.3.0]: https://github.com/joelryan2k/opinionated-structlog-config/releases/tag/v0.3.0
[0.2.0]: https://github.com/joelryan2k/opinionated-structlog-config/releases/tag/v0.2.0
