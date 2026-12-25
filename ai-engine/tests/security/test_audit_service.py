"""Tests for audit labels and log scrubbing (services/audit_service.py)."""

import logging

from app.schemas.guardrail import SecurityVerdict, ThreatCategory
from app.services.audit_service import (
    SecretScrubbingFilter,
    redact_secrets,
    threat_summary,
)


def test_threat_summary_lists_every_category():
    v = SecurityVerdict(detected_entities=[ThreatCategory.CREDIT_CARD, ThreatCategory.EMAIL])
    assert threat_summary(v) == "CREDIT_CARD,EMAIL"


def test_threat_summary_none():
    assert threat_summary(SecurityVerdict(detected_entities=[ThreatCategory.NONE])) == "NONE"
    assert threat_summary(SecurityVerdict()) == "NONE"


def test_threat_summary_skips_none_and_duplicates():
    v = SecurityVerdict(detected_entities=[
        ThreatCategory.NONE, ThreatCategory.POISONED_CHUNK, ThreatCategory.POISONED_CHUNK,
    ])
    assert threat_summary(v) == "POISONED_CHUNK"


def test_threat_summary_fits_the_database_column():
    v = SecurityVerdict(detected_entities=list(ThreatCategory))
    assert len(threat_summary(v)) <= 64


def test_redact_secrets_hides_provider_key_header():
    line = "headers={'x-provider-api-key': 'live-key-123456', 'accept': 'json'}"
    out = redact_secrets(line)
    assert "live-key-123456" not in out
    assert "x-provider-api-key': '[REDACTED]" in out
    assert "'accept': 'json'" in out


def test_redact_secrets_hides_bearer_header():
    out = redact_secrets("Authorization: Bearer abcdefghijklmnopqrstuvwxyz123")
    assert "abcdefghijklmnopqrstuvwxyz123" not in out


def test_log_filter_scrubs_messages_and_args():
    record = logging.LogRecord(
        "app", logging.INFO, __file__, 1,
        "user sent %s with key %s", ("4111 1111 1111 1111", "sk-proj-abcdefghijklmnop1234"), None,
    )
    assert SecretScrubbingFilter().filter(record) is True
    message = record.getMessage()
    assert "4111" not in message and "sk-proj" not in message
    assert "[CREDIT_CARD_REDACTED]" in message


def test_log_filter_leaves_clean_messages_unchanged():
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "request took %d ms", (42,), None)
    SecretScrubbingFilter().filter(record)
    assert record.getMessage() == "request took 42 ms"
    assert record.args == (42,)
