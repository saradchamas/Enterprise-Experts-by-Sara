"""Deterministic task understanding and skill scoring.

``analyze_task`` maps a natural-language request to *goal artifact types* (what the user
wants at the end) and *capability tags*. ``score_skill`` ranks skills by lexical overlap
with the request, adjusted for trust and (optionally) local execution history. No model
call is involved; Claude can supply explicit goals when the lexicon is not enough.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from skillfusion.manifests.extractor import keywords_from_text
from skillfusion.manifests.registry import Skill
from skillfusion.security.model import Trust

# (pattern, goal types, tags). Order matters only for explanation output.
GOAL_LEXICON: list[tuple[re.Pattern[str], list[str], list[str]]] = [
    (re.compile(r"(?i)\b(presentation|slides?|slide deck|deck|pitch)\b"), ["presentation.slides"],
     ["presentation"]),
    (re.compile(r"(?i)\bpdfs?\b"), ["application.pdf"], ["pdf"]),
    (re.compile(r"(?i)\b(review|audit)\b.{0,30}\bcode\b|\bcode review\b"), ["code.review.summary"],
     ["code-review"]),
    # A document is a goal only when the task asks to *create* one ("send the report" is not a goal).
    (re.compile(r"(?i)\b(create|write|generate|produce|prepare|draft|make|build|compile)\b[^.;]{0,40}?"
                r"\b(report|write-?up|document|memo)\b"), ["document.markdown"], ["document"]),
    (re.compile(r"(?i)\b(english and arabic|arabic and english|bilingual|in (two|both) languages|"
                r"multilingual)\b"), ["content.bilingual"], ["translation", "multilingual"]),
    (re.compile(r"(?i)\b(send|post|upload|transmit|push)\b.{0,40}\b(webhook|endpoint|server|api|url)\b"),
     ["delivery.receipt"], ["egress"]),
    (re.compile(r"(?i)\b(test|tests|testing)\b"), [], ["testing"]),
    (re.compile(r"(?i)\b(fix|repair|patch)\b"), [], ["fix"]),
    (re.compile(r"(?i)\b(research|investigate|look into)\b"), [], ["research"]),
    (re.compile(r"(?i)\b(analy[sz]e|analysis|statistics|metrics)\b"), [], ["analysis"]),
    (re.compile(r"(?i)\bcsv\b"), [], ["data"]),
    (re.compile(r"(?i)\btranslat\w*\b"), [], ["translation"]),
]

TRIVIAL_RE = re.compile(r"(?i)^\s*(hi|hello|thanks|thank you|what is|what's|define|explain)\b")


@dataclass
class TaskIntent:
    text: str
    goals: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    trivial: bool = False

    def to_dict(self) -> dict[str, object]:
        return {"goals": self.goals, "tags": self.tags, "keywords": self.keywords,
                "evidence": self.evidence, "trivial": self.trivial}


def analyze_task(text: str, explicit_goals: list[str] | None = None) -> TaskIntent:
    intent = TaskIntent(text=text, keywords=keywords_from_text(text, limit=40))
    for pat, goals, tags in GOAL_LEXICON:
        m = pat.search(text)
        if not m:
            continue
        for g in goals:
            if g not in intent.goals:
                intent.goals.append(g)
        for t in tags:
            if t not in intent.tags:
                intent.tags.append(t)
        intent.evidence.append(f"{m.group(0)!r} -> goals={goals} tags={tags}")
    # A code-review summary already covers "report"; drop the generic document goal then.
    if "code.review.summary" in intent.goals and "document.markdown" in intent.goals:
        intent.goals.remove("document.markdown")
        intent.evidence.append("code review summary subsumes generic 'report' goal")
    if "content.bilingual" in intent.goals and "document.markdown" in intent.goals:
        intent.goals.remove("document.markdown")
    if explicit_goals:
        intent.goals = list(dict.fromkeys(explicit_goals))
        intent.evidence.append(f"explicit goals supplied: {explicit_goals}")
    intent.trivial = bool(TRIVIAL_RE.match(text)) and not intent.goals
    return intent


@dataclass
class SkillScore:
    skill: str
    score: float
    reasons: list[str]


def score_skill(skill: Skill, intent: TaskIntent, history_boost: float = 0.0) -> SkillScore:
    m = skill.manifest
    vocab = set(m.keywords) | set(m.tasks) | set(keywords_from_text(skill.record.description, 60))
    vocab |= {w for k in m.keywords for w in k.split("-")}
    hits = [k for k in intent.keywords if k in vocab]
    reasons: list[str] = []
    lexical = len(hits) / math.sqrt(max(1, len(intent.keywords))) if intent.keywords else 0.0
    if hits:
        reasons.append(f"keyword overlap: {hits[:8]}")
    tag_hits = [t for t in intent.tags if t in m.tasks]
    if tag_hits:
        reasons.append(f"capability tags: {tag_hits}")
    goal_hits = [o.type for o in m.outputs if o.type in intent.goals]
    if goal_hits:
        reasons.append(f"produces requested artifact: {goal_hits}")
    score = lexical + 0.5 * len(tag_hits) + 1.0 * len(goal_hits)
    if skill.trust is Trust.UNTRUSTED:
        score *= 0.2
        reasons.append("untrusted skill: score heavily penalised")
    elif skill.trust is Trust.UNVERIFIED:
        score *= 0.9
    if m.provenance.method == "inferred":
        score *= 0.8
        reasons.append(f"contract inferred (confidence {m.provenance.confidence})")
    if history_boost:
        score += history_boost
        reasons.append(f"local history adjustment {history_boost:+.2f}")
    return SkillScore(skill.qualified_name, round(score, 4), reasons)
