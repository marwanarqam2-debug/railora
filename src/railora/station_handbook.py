"""Station operations handbook: the procedures behind the registers.

Every register in this round encodes a procedure; this module states
those procedures in one place so a duty manager can read why the
software refuses what it refuses. Topics are structured data --
summary, steps in order, and the escalation trigger -- searchable by
word, and each names the register that records it, so guidance and
evidence stay linked. Thresholds stated here are the same numbers
the domain code enforces (crowd levels, drill interval, cleaning
remedial bands); if a threshold changes in code, it changes here in
the same commit or the handbook is lying.
"""

from __future__ import annotations

from railora import values
from railora.errors import NotFoundError, ValidationError
from railora.station_handbook_passenger import PASSENGER_TOPICS
from railora.station_handbook_topic import HandbookTopic
from railora.station_handbook_topics import OPERATIONS_TOPICS

_TOPICS = OPERATIONS_TOPICS + PASSENGER_TOPICS

__all__ = [
    "HandbookTopic",
    "get_topic",
    "handbook_index",
    "list_topics",
    "search_topics",
    "topics_for_register",
]


def list_topics() -> list[HandbookTopic]:
    """Every handbook topic, in procedure order."""
    return list(_TOPICS)


def get_topic(code: str) -> HandbookTopic:
    wanted = code.strip().lower()
    for topic in _TOPICS:
        if topic.code == wanted:
            return topic
    raise NotFoundError(
        f"handbook topic {code} does not exist", code="handbook_topic_not_found"
    )


def search_topics(word: str) -> list[HandbookTopic]:
    """Topics whose title, summary or steps mention a word."""
    needle = word.strip().lower()
    if len(needle) < 3:
        raise ValidationError("search word must be at least three characters")
    return [
        topic
        for topic in _TOPICS
        if needle in topic.title.lower()
        or needle in topic.summary.lower()
        or any(needle in step.lower() for step in topic.steps)
    ]


def topics_for_register(register: str) -> list[HandbookTopic]:
    """Topics that explain one register, by table name."""
    wanted = register.strip().lower()
    return [topic for topic in _TOPICS if topic.register == wanted]


def handbook_index() -> values.Report:
    """Topic codes, titles and registers for a contents page."""
    return {
        "topics": [
            {"code": topic.code, "title": topic.title, "register": topic.register}
            for topic in _TOPICS
        ],
        "count": len(_TOPICS),
    }
