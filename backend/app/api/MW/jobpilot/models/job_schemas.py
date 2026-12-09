from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.api.LLM.schemas import ExtractedJob


JobSource = Literal[
    "manual",
    "linkedin",
    "naukri",
    "gmail",
    "authorized_api",
    "adzuna"
]


JobStatus = Literal[
    "discovered",
    "saved",
    "applied",
    "interviewing",
    "rejected",
    "offered",
    "archived",
]


class JobImportRequest(BaseModel):
    source: JobSource = "manual"

    external_id: str | None = Field(
        default=None,
        max_length=255,
    )

    source_url: HttpUrl | None = None

    job: ExtractedJob

    raw_metadata: dict[str, Any] = Field(
        default_factory=dict,
    )

    model_config = ConfigDict(extra="forbid")


class JobRecord(BaseModel):
    id: str

    source: str
    source_url: str | None = None

    job_title: str
    company_name: str | None = None
    location: str | None = None

    employment_type: str | None = None

    experience_min: float | None = None
    experience_max: float | None = None

    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = None

    description: str | None = None

    created_at: datetime
    updated_at: datetime


class JobListResponse(BaseModel):
    success: bool = True
    total: int
    jobs: list[dict[str, Any]]


class JobStatusUpdateRequest(BaseModel):
    status: JobStatus | None = None
    is_saved: bool | None = None
    is_hidden: bool | None = None

    model_config = ConfigDict(extra="forbid")