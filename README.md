# Basic config

settings.py

```
import opinionated_structlog_config
opinionated_structlog_config.configure_for_structlog()
```
# Django

settings.py

```
import opinionated_structlog_config.django
LOGGING = opinionated_structlog_config.django.configure_django_for_structlog(MIDDLEWARE)
```

`MIDDLEWARE` must contain `AuthenticationMiddleware`; the request and access log
middleware are inserted right after it.

Every request writes one `access` line: `log_stream="access"`, `audit`, `usr`,
`http.method/route/status_code`, `duration` (ns) and ID-only `view_kwargs`. Every line
in the request also gets `network.client.ip` and `request_id`; `usr` is
also bound to every other log line in the request. Route on `log_stream` and
`audit:true` to keep audit lines long-term.

Optional hooks (dotted paths). The middleware reads them from the
`OPINIONATED_STRUCTLOG_CONFIG` setting (as Celery does), so use that name. It is
also passed to `configure_django_for_structlog` because that runs while
`settings.py` is still loading, before Django settings can be read:

```
OPINIONATED_STRUCTLOG_CONFIG = {
    "ACCESS_LOG": {
        # fn(request) -> usr dict. Must return {} when anonymous (marks the
        # request not audited). Default: {id, name}.
        "USER_FIELDS": "myapp.logging.user_fields",
        # fn(request, response) -> bool, only called for logged-in users.
        # Default skips /health/ and /static/; wrap default_audit_filter to extend it.
        "AUDIT_FILTER": "myapp.logging.audit_filter",
    },
}
LOGGING = opinionated_structlog_config.django.configure_django_for_structlog(MIDDLEWARE, config=OPINIONATED_STRUCTLOG_CONFIG)
```

Security events (no Django needed): `from opinionated_structlog_config.security import security_event`,
then `security_event("login", "failure", usr={"name": ...})` (non-success logs at warning).

# Celery

celery.py

```
from opinionated_structlog_config.celery import configure_celery_for_structlog
configure_celery_for_structlog(app)
```

# Sentry

OPINIONATED_STRUCTLOG_CONFIG = {
    'SENTRY': {
        'DSN': '<dsn>',
        'OPTIONS': {
            'traces_sample_rate': sentry_rate,
            'profiles_sample_rate': sentry_rate,
            'environment': sentry_env,
        }
    }
}

# Anything in OPTIONS is passed straight to sentry_sdk.init(). Sentry defaults to
# include_local_variables=False here; override it in OPTIONS if you want locals
# attached to stack frames.

import opinionated_structlog_config.django
LOGGING = opinionated_structlog_config.django.configure_django_for_structlog(MIDDLEWARE, config=OPINIONATED_STRUCTLOG_CONFIG)