"""Request schemas for the API."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None

    @field_validator("message")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("message is empty")
        return v


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class FixIn(BaseModel):
    payer: str = Field(min_length=1, max_length=100)
    plan_type: str | None = Field(default=None, max_length=64)
    state: str | None = Field(default=None, max_length=8)
    group_code: str | None = Field(default=None, max_length=4)
    carc: str = Field(min_length=1, max_length=8)
    rarcs: list[str] = Field(default_factory=list, max_length=10)
    category: str | None = Field(default=None, max_length=64)
    root_cause: str = Field(min_length=3, max_length=2000)
    fix_applied: str = Field(min_length=3, max_length=2000)
    documents_used: str | None = Field(default=None, max_length=1000)
    outcome: Literal["paid", "partially_paid", "upheld", "pending"]
    resolved_on: dt.date | None = None
    notes: str | None = Field(default=None, max_length=2000)


class IngestionJobIn(BaseModel):
    kind: Literal["reindex", "fetch", "report"]
    source_id: str | None = None
    url: str | None = None
    dry_run: bool = True
