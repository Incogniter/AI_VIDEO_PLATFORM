from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from app.api.LLM.schemas import ExtractedJob


class JobDescriptionRequest(BaseModel):
    job_description: str = Field(
        min_length=50,
        max_length=30000,
    )


class CandidateJobRequest(BaseModel):
    candidate_profile: dict[str, Any] = Field(
        min_length=1,
    )

    job: ExtractedJob

    model_config = ConfigDict(
        extra="forbid",
    )


class ResumeTailoringRequest(BaseModel):
    candidate_profile: dict[str, Any] = Field(
        min_length=1,
    )

    job: ExtractedJob

    model_config = ConfigDict(
        extra="forbid",
    )


class EmailClassificationRequest(BaseModel):
    subject: str = Field(
        default="",
        max_length=998,
    )

    body: str = Field(
        default="",
        max_length=30000,
    )

    @model_validator(mode="after")
    def validate_email_content(self):
        if not self.subject.strip() and not self.body.strip():
            raise ValueError(
                "Email subject or body is required."
            )

        return self