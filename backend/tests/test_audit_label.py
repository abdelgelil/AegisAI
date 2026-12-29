from app.schemas.guardrail import SecurityVerdict, ThreatCategory
from app.services.audit_service import OUTPUT_WITHHELD_MESSAGE, audit_label


def test_blocked_and_withheld_are_told_apart():
    entities = [ThreatCategory.UNSAFE_CONTENT]
    blocked = SecurityVerdict(action="block", detected_entities=entities)
    withheld = SecurityVerdict(message=OUTPUT_WITHHELD_MESSAGE, detected_entities=entities)
    assert audit_label(blocked) == "BLOCKED,UNSAFE_CONTENT"
    assert audit_label(withheld) == "WITHHELD,UNSAFE_CONTENT"


def test_clean_request_keeps_its_label():
    assert audit_label(SecurityVerdict(detected_entities=[ThreatCategory.NONE])) == "NONE"
