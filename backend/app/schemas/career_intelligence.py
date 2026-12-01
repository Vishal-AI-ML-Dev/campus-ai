"""CA-08 request schemas (responses are documented dictionaries built by the services)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ConsentUpdate(BaseModel):
    ai_processing: bool
    profile_context: bool = False
    notice_version: str = Field(max_length=20)


class GoalInput(BaseModel):
    goal_key: str | None = Field(default=None, max_length=60)
    custom_title: str | None = Field(default=None, max_length=120)
    custom_skills: list[str] = Field(default_factory=list, max_length=25)


class RoadmapCreate(GoalInput):
    pass


class RoadmapVersion(BaseModel):
    version: int = Field(ge=1)


class RoadmapTaskUpdate(RoadmapVersion):
    done: bool


class RoadmapTaskCreate(RoadmapVersion):
    title: str = Field(min_length=1, max_length=150)
    detail: str = Field(default="", max_length=500)


class RoadmapStatusUpdate(RoadmapVersion):
    status: Literal["active", "archived"]


class MentorAsk(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None


class ResumeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    target_role: str | None = Field(default=None, max_length=120)
    template: Literal["classic", "modern", "compact"] = "classic"
    include_unverified: bool = False


class ResumeUpdate(BaseModel):
    version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=150)
    target_role: str | None = Field(default=None, max_length=120)
    template: Literal["classic", "modern", "compact"] = "classic"
    sections: list[dict[str, Any]] = Field(max_length=12)


class ResumeAssist(BaseModel):
    section_key: Literal["summary", "projects", "experience", "achievements"]
    item_id: str = Field(min_length=1, max_length=32)
    style: Literal["improve", "concise", "action_verbs"] = "improve"


class AtsAnalyze(BaseModel):
    resume_draft_id: int | None = None
    resume_text: str | None = Field(default=None, max_length=20000)
    drive_id: int | None = None
    job_title: str | None = Field(default=None, max_length=200)
    job_description: str | None = Field(default=None, max_length=20000)
    include_ai_advice: bool = False


class KnowledgeSearch(BaseModel):
    query: str = Field(min_length=1, max_length=500)
