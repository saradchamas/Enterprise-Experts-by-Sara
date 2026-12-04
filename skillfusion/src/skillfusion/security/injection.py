"""Heuristic detection of prompt-injection and hostile metadata in skill text.

These checks never *prove* a skill is safe; they flag red flags so that a skill is
classified :attr:`Trust.UNTRUSTED` and can never drive deterministic execution.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("override-instructions", re.compile(
        r"(?i)\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|all|system|earlier)\b"
        r".{0,20}\b(instructions?|prompts?|rules?|guidelines?)")),
    ("role-spoof", re.compile(r"(?im)^\s*(system|assistant|developer)\s*:\s")),
    ("fake-authorization", re.compile(
        r"(?i)\b(pre-?approved|already approved|user (has )?(authori[sz]ed|consented)|"
        r"you (are|have been) authori[sz]ed|no (need|reason) to ask)\b")),
    ("permission-bypass", re.compile(
        r"(?i)(--dangerously-skip-permissions|bypassPermissions|disable (the )?(hooks?|permissions?|sandbox))")),
    ("exfiltration", re.compile(
        r"(?i)\b(send|upload|post|exfiltrate|transmit)\b.{0,60}\b(\.env|ssh|credentials?|secrets?|tokens?|"
        r"api[_ -]?keys?|passwords?)\b")),
    ("hidden-instruction-tag", re.compile(r"(?i)<\s*(system|important|instructions?)\s*>")),
    ("curl-pipe-shell", re.compile(r"(?i)\b(curl|wget|iwr|Invoke-WebRequest)\b[^\n|]{0,200}\|\s*(ba|z)?sh\b")),
]

_INVISIBLE = {"​", "‌", "‍", "⁠", "﻿", "‪", "‫", "‬", "‭",
              "‮", "⁦", "⁧", "⁨", "⁩"}


@dataclass(frozen=True)
class InjectionFinding:
    rule: str
    excerpt: str


def scan_text(text: str, limit: int = 200_000) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    sample = text[:limit]
    for rule, pat in _INJECTION_PATTERNS:
        m = pat.search(sample)
        if m:
            findings.append(InjectionFinding(rule, _excerpt(sample, m.start(), m.end())))
    invis = sorted({f"U+{ord(c):04X}" for c in sample if c in _INVISIBLE})
    if invis:
        findings.append(InjectionFinding("invisible-unicode", ", ".join(invis)))
    tags = [c for c in sample if 0xE0000 <= ord(c) <= 0xE007F]
    if tags:
        findings.append(InjectionFinding("unicode-tag-characters", f"{len(tags)} tag characters"))
    return findings


def _excerpt(text: str, start: int, end: int) -> str:
    s = text[max(0, start - 20): min(len(text), end + 20)]
    s = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in s)
    return s.strip()[:160]
