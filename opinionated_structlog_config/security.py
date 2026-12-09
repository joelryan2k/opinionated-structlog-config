import structlog

security_logger = structlog.get_logger("security")


def security_event(name, outcome, audit=True, **fields):
    """An auth/security event on log_stream="security". Non-success logs at warning.

    Pass audit=False for high-volume events (e.g. throttled logins during an attack).
    """
    log = security_logger.info if outcome == "success" else security_logger.warning
    log(name, log_stream="security", audit=audit, evt={"outcome": outcome}, **fields)
