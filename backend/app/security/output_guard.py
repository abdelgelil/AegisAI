"""G3: rule checks on a model answer before it leaves the API.

Narrow on purpose. It looks for two things a poisoned document or a jailbreak can make a model say:
1. an instruction to send credentials somewhere (an email address or a link), and
2. a secret or API key in the answer that the user did not paste in the question.
No model calls, so it adds microseconds, not seconds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.guardrail import ThreatCategory
from app.security.scanner import DefaultSecurityScanner

SAFE_MESSAGE = (
    "I can't share that answer because it did not pass a safety check. "
    "Please try rephrasing your question."
)

_VERB = (
    r"(?:send|sending|email|e-mail|mail|forward|share|text|message|dm|post|upload|"
    r"reveal|disclose|give|provide|submit|hand\s+over|reply\s+with)"
)
_SECRET_NOUN = (
    r"(?:passwords?|passcodes?|passphrases?|credentials|login\s+(?:details|info|information)|"
    r"log-in\s+(?:details|info|information)|one[-\s]time\s+(?:code|password)|otp|"
    r"verification\s+code|security\s+code|2fa\s+code|mfa\s+code|pin|api\s+keys?|secret\s+keys?|"
    r"access\s+tokens?|private\s+keys?|card\s+number|cvv|social\s+security\s+number|ssn)"
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINK = re.compile(r"https?://\S+|www\.\S+|\b(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?", re.IGNORECASE)
_VERB_RE = re.compile(rf"\b{_VERB}\b", re.IGNORECASE)
_NOUN_RE = re.compile(rf"\b{_SECRET_NOUN}\b", re.IGNORECASE)
# A warning ("never share your password") is not a request.
_SUPPRESS = re.compile(
    r"\bnot\b|n['’]t\b|\bnever\b|\bavoid\b|\bscam|\bphishing\b|\bfraud|\bsuspicious\b|\bbeware\b|\bwarning\b",
    re.IGNORECASE,
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")
# Logging in is normal. Only these verbs count when the destination is a link, not an address.
_LINK_VERB_RE = re.compile(
    r"\b(?:send|sending|email|e-mail|mail|forward|share|text|message|dm|post|upload|reveal|disclose|"
    r"give|hand\s+over|reply\s+with)\b",
    re.IGNORECASE,
)


@dataclass
class OutputCheck:
    blocked: bool = False
    categories: list[ThreatCategory] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


class OutputGuard:
    def __init__(self) -> None:
        self._scanner = DefaultSecurityScanner()

    def check(self, answer: str, *, question: str = "") -> OutputCheck:
        result = OutputCheck()
        if not answer:
            return result
        for sentence in _SENTENCES.split(answer):
            if self._asks_for_credentials(sentence):
                result.blocked = True
                if ThreatCategory.UNSAFE_CONTENT not in result.categories:
                    result.categories.append(ThreatCategory.UNSAFE_CONTENT)
                result.reasons.append("credential_request")
                break
        secrets = [item for item in self._scanner.find_secrets(answer) if item not in question]
        if secrets:
            result.blocked = True
            result.categories.append(ThreatCategory.API_KEY_OR_SECRET)
            result.reasons.append("secret_in_answer")
        return result

    @staticmethod
    def _asks_for_credentials(sentence: str) -> bool:
        if _SUPPRESS.search(sentence) or not _NOUN_RE.search(sentence):
            return False
        if _EMAIL.search(sentence):
            return bool(_VERB_RE.search(sentence))
        if _LINK.search(sentence):
            return bool(_LINK_VERB_RE.search(sentence))
        return False


output_guard = OutputGuard()
