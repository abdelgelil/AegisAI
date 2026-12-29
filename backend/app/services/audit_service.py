"""Audit and logging safety helpers.

Owner: Ganna (Guardrails).

Rule: never store or print raw card numbers, passwords, API keys or the
X-Provider-Api-Key header. The audit table only gets category labels
(e.g. "CREDIT_CARD,EMAIL") and routing decisions, and every log line passes
through a filter that redacts secrets before it is written.
"""

from __future__ import annotations

import logging
import re

from app.schemas.guardrail import SecurityVerdict, ThreatCategory

# gateway_audit_logs.threat_category is VARCHAR(64).
_THREAT_COLUMN_LENGTH = 64
OUTPUT_WITHHELD_MESSAGE = "Answer withheld by output policy."

# Header-style secrets that content patterns may miss, e.g. a log line that
# prints request headers: {'x-provider-api-key': 'abc123...'}
_SENSITIVE_HEADERS = re.compile(
    r"(?P<name>x-provider-api-key|authorization|api[-_]?key|cookie)"
    r"(?P<sep>[\"']?\s*[:=]\s*[\"']?)"
    r"(?P<value>[^\s\"',}]+(?: [^\s\"',}]+)?)",
    re.IGNORECASE,
)

_redactor = None


def _scanner():
    # Imported lazily: the scanner imports settings, and logging is set up early.
    global _redactor
    if _redactor is None:
        from app.security.scanner import DefaultSecurityScanner

        _redactor = DefaultSecurityScanner()
    return _redactor


def threat_summary(verdict: SecurityVerdict) -> str:
    """All detected categories as one label string, e.g. "CREDIT_CARD,EMAIL".

    Previously only the first category was stored, so a prompt with a card
    number and an email was logged as just CREDIT_CARD.
    """
    labels: list[str] = []
    for category in verdict.detected_entities:
        if category != ThreatCategory.NONE and category.value not in labels:
            labels.append(category.value)
    if not labels:
        return ThreatCategory.NONE.value
    return ",".join(labels)[:_THREAT_COLUMN_LENGTH]


def audit_label(verdict: SecurityVerdict) -> str:
    """Threat labels, led by what was done when the request or answer was stopped.

    The categories alone cannot tell a blocked request from a withheld answer.
    The marker goes first so the column limit never cuts it off.
    """
    summary = threat_summary(verdict)
    if verdict.action == "block" or verdict.is_injection_detected:
        marker = "BLOCKED"
    elif verdict.message == OUTPUT_WITHHELD_MESSAGE:
        marker = "WITHHELD"
    else:
        return summary
    return f"{marker},{summary}"[:_THREAT_COLUMN_LENGTH]


def redact_secrets(text: str) -> str:
    """Remove secrets, cards, personal data and sensitive header values from text."""
    redacted = _scanner().redact(text)
    return _SENSITIVE_HEADERS.sub(lambda m: f"{m.group('name')}{m.group('sep')}[REDACTED]", redacted)


class SecretScrubbingFilter(logging.Filter):
    """Logging filter that redacts every record before any handler writes it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a malformed log call must never break a request
            return True
        cleaned = redact_secrets(message)
        if cleaned != message:
            record.msg = cleaned
            record.args = ()
        return True


_SCRUB_FILTER = SecretScrubbingFilter()
_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "app", "celery")


def install_log_scrubbing() -> None:
    """Attach the filter to the app's loggers and their handlers (safe to call twice).

    Handlers are covered as well as loggers because records from child loggers
    (e.g. app.api.v1.endpoints.documents) skip parent logger filters but still
    pass through the parent's handlers.
    """
    for name in _LOGGERS:
        logger = logging.getLogger(name)
        if _SCRUB_FILTER not in logger.filters:
            logger.addFilter(_SCRUB_FILTER)
        for handler in logger.handlers:
            if _SCRUB_FILTER not in handler.filters:
                handler.addFilter(_SCRUB_FILTER)
