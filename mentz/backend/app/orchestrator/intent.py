"""Intent classification.

Rule/keyword based by design: the routing decision has five outcomes and a
trained classifier would add a model dependency without improving them. The
matched keyword is reported in the trace so routing is never a black box.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

INTENTS = ("tutor", "roadmap", "resource", "assessment", "progress")

KEYWORDS: dict[str, tuple[str, ...]] = {
    "roadmap": (
        "roadmap", "learning path", "study plan", "curriculum", "where do i start",
        "what should i learn", "next topic", "plan my",
    ),
    "assessment": (
        "quiz", "test me", "assess", "assessment", "practice question", "exam",
        "evaluate me", "check my understanding",
    ),
    "resource": (
        "resource", "link", "article", "video", "tutorial", "documentation",
        "book", "course", "where can i read",
    ),
    "progress": (
        "progress", "how am i doing", "mastery", "dashboard", "stats",
        "completed so far", "weak areas",
    ),
}


@dataclass
class IntentDecision:
    intent: str
    source: str  # "explicit" | "keyword" | "default"
    matched: str | None = None

    def as_dict(self) -> dict:
        return {"intent": self.intent, "source": self.source, "matched": self.matched}


def classify(message: str, explicit_intent: str | None = None) -> IntentDecision:
    if explicit_intent:
        normalised = explicit_intent.strip().lower()
        if normalised in INTENTS:
            return IntentDecision(intent=normalised, source="explicit")

    text = re.sub(r"\s+", " ", (message or "").strip().lower())
    best: tuple[str, str] | None = None
    for intent, keywords in KEYWORDS.items():
        for keyword in keywords:
            if keyword in text and (best is None or len(keyword) > len(best[1])):
                best = (intent, keyword)
    if best is not None:
        return IntentDecision(intent=best[0], source="keyword", matched=best[1])

    return IntentDecision(intent="tutor", source="default")
