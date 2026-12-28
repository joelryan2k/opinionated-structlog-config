import os
import structlog
import logging

timestamper = structlog.processors.TimeStamper(fmt="iso")


# sentry-sdk collects everything it isn't told not to, so every setting is listed
# here, and a test fails when the locked SDK has one that isn't.
# frame_context_lines is left on: it is our own source code.
_DATA_COLLECTION = {
    'user_info': False,
    'stack_frame_variables': False,
    'frame_context_lines': 5,
    'cookies': {'mode': 'off'},
    'http_headers': {'request': {'mode': 'off'}},
    'http_bodies': [],
    'url_query_params': {'mode': 'off'},
    'database_query_data': False,
    'queues': False,
    'graphql': {'document': False, 'variables': False},
    'gen_ai': {'inputs': False, 'outputs': False},
    'mcp': {'inputs': False, 'outputs': False},
}


def _merge(defaults: dict, overrides: dict):
    merged = dict(defaults)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            value = _merge(merged[key], value)
        merged[key] = value
    return merged


def _configure_sentry(config: dict):
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    sentry_config = config['SENTRY']

    dsn = sentry_config['DSN']
    sentry_options = dict(sentry_config.get('OPTIONS', {}))
    data_collection = _merge(_DATA_COLLECTION, sentry_options.pop('data_collection', {}))

    sentry_sdk.init(
        dsn=dsn,
        integrations=[
            # SentryProcessor sends events and breadcrumbs, so this must not.
            LoggingIntegration(
                level=None,
                event_level=None,
                breadcrumb_level=None,
            ),
        ],
        data_collection=data_collection,
        **{
            'attach_stacktrace': False,
            'max_request_body_size': 'never',
            **sentry_options,
        },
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
    network = event_dict.get("network") or {}
    # `network` may be a caller's own field (network="mainnet"): leave it alone.
    if "ip" in event_dict and isinstance(network, dict):
        event_dict["network"] = {
            **network,
            "client": {**network.get("client", {}), "ip": event_dict.pop("ip")},
        }
    return event_dict


# data_collection does not cover log fields, and SentryProcessor forwards them all.
def _without_personal_fields(event_dict):
    fields = dict(event_dict)

    for key in ('usr', 'ip'):
        fields.pop(key, None)

    if isinstance(fields.get('network'), dict):
        network = dict(fields.pop('network'))
        network.pop('client', None)
        if network:
            fields['network'] = network

    # django-structlog logs "METHOD /path?query". Anything else under this key
    # (such as a request object) could carry the query string too, so drop it.
    request = fields.pop('request', None)
    if isinstance(request, str):
        fields['request'] = request.split('?', 1)[0]

    return fields


def _sentry_processor():
    """SentryProcessor, fed a filtered copy so the log line itself is unchanged."""
    from structlog_sentry import SentryProcessor

    sentry_processor = SentryProcessor(event_level=logging.ERROR)

    def send_to_sentry(logger, method_name, event_dict):
        fields = _without_personal_fields(event_dict)
        sent = sentry_processor(logger, method_name, fields)
        event_dict.pop('sentry_skip', None)
        if 'sentry_id' in sent:
            event_dict['sentry_id'] = sent['sentry_id']
        return event_dict

    return send_to_sentry


def common_configure_structlog(config: dict):
    sentry_processors = []

    if 'SENTRY' in config:
        sentry_processors.append(_sentry_processor())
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
