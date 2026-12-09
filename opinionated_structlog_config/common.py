import os
import structlog
import logging

timestamper = structlog.processors.TimeStamper(fmt="iso")


def _configure_sentry(config: dict):
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    sentry_config = config['SENTRY']

    dsn = sentry_config['DSN']
    sentry_options = sentry_config.get('OPTIONS', {})

    sentry_sdk.init(
        dsn=dsn,
        integrations=[
            LoggingIntegration(
                level=None,
                event_level=None,
            ),
        ],
        **{'include_local_variables': False, **sentry_options},
    )

# The access log line replaces these; it has the status code plus the duration.
# 5xx request_finished (logged at error) is kept so error tracking still sees it.
def drop_django_structlog_request_lines(logger, method_name, event_dict):
    if event_dict.get("logger") == "django_structlog.middlewares.request" and (
        event_dict.get("event") == "request_started"
        or (event_dict.get("event") == "request_finished" and method_name not in ("error", "critical"))
    ):
        raise structlog.DropEvent
    return event_dict


# django-structlog binds the client address as `ip`; Datadog's standard attribute
# (GeoIP, threat intel) is network.client.ip.
def rename_ip_to_network_client_ip(logger, method_name, event_dict):
    if "ip" in event_dict:
        network = event_dict.get("network") or {}
        event_dict["network"] = {
            **network,
            "client": {**network.get("client", {}), "ip": event_dict.pop("ip")},
        }
    return event_dict


def common_configure_structlog(config: dict):
    sentry_processors = []

    if 'SENTRY' in config:
        from structlog_sentry import SentryProcessor
        sentry_processors.append(SentryProcessor(event_level=logging.ERROR))
        _configure_sentry(config)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            rename_ip_to_network_client_ip,
            structlog.stdlib.filter_by_level,
            timestamper,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            drop_django_structlog_request_lines,
        ] + sentry_processors + [
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

def is_running_in_container():
    if not os.path.exists('/proc/self/cgroup'):
        return False
    
    if os.environ.get('STRUCTLOG_JSON'):
        return True
    
    with open('/proc/self/cgroup', 'r') as fh:
        file_contents = fh.read()

        return 'containerd' in file_contents or 'docker' in file_contents or '/ecs/' in file_contents

def build_formatter(force_json_output = False):
    pre_chain = [
        structlog.contextvars.merge_contextvars,
        rename_ip_to_network_client_ip,
        timestamper,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.stdlib.ExtraAdder(),
    ]

    if force_json_output or is_running_in_container():
        processor = structlog.processors.JSONRenderer()
    else:
        processor = structlog.dev.ConsoleRenderer()

    return {
        "()": structlog.stdlib.ProcessorFormatter,
        "processor": processor,
        "foreign_pre_chain": pre_chain,
    }
