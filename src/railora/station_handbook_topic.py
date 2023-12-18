"""The handbook topic record, shared by data and lookup modules."""

from __future__ import annotations

from dataclasses import dataclass

from railora import records


@dataclass(frozen=True)
class HandbookTopic(records.Record):
    code: str
    title: str
    register: str
    summary: str
    steps: tuple[str, ...]
    escalation: str
