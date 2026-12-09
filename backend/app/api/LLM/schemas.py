from typing import Literal

from pydantic import BaseModel, Field


# =========================================================
# JOB EXTRACTION
# =========================================================

class ExtractedJob(BaseModel):

    job_title: str

    company_name: str | None = None

    location: str | None = None

    employment_type: str | None = None

    experience_min: float | None = None

    experience_max: float | None = None

    salary_min: float | None = None

    salary_max: float | None = None

    currency: str | None = None

    required_skills: list[str] = Field(
        default_factory=list
    )

    preferred_skills: list[str] = Field(
        default_factory=list
    )

    responsibilities: list[str] = Field(
        default_factory=list
    )

    qualifications: list[str] = Field(
        default_factory=list
    )

    description: str | None = None


# =========================================================
# JOB MATCHING
# =========================================================

class JobMatchResult(BaseModel):

    match_score: int = Field(
        ge=0,
        le=100,
    )

    matching_skills: list[str] = Field(
        default_factory=list
    )

    missing_skills: list[str] = Field(
        default_factory=list
    )

    partially_matching_skills: list[str] = Field(
        default_factory=list
    )

    experience_match: Literal[
        "strong",
        "good",
        "partial",
        "weak",
        "unknown",
    ]

    recommendation: Literal[
        "strong_match",
        "good_match",
        "possible_match",
        "weak_match",
    ]

    reasoning: str


# =========================================================
# SKILL GAP ANALYSIS
# =========================================================

class SkillGapResult(BaseModel):

    existing_skills: list[str] = Field(
        default_factory=list
    )

    missing_skills: list[str] = Field(
        default_factory=list
    )

    transferable_skills: list[str] = Field(
        default_factory=list
    )

    learning_recommendations: list[str] = Field(
        default_factory=list
    )


# =========================================================
# RESUME TAILORING
# =========================================================

class TailoredExperience(BaseModel):
    """
    Tailored content associated with an existing employer
    and role from the candidate's career profile.
    """

    company: str

    role: str

    bullets: list[str] = Field(
        default_factory=list
    )


class TailoredProject(BaseModel):
    """
    Tailored content associated with an existing project.
    """

    name: str

    bullets: list[str] = Field(
        default_factory=list
    )


class TailoredResumeContent(BaseModel):

    professional_summary: str

    technical_skills: list[str] = Field(
        default_factory=list
    )

    experience: list[TailoredExperience] = Field(
        default_factory=list
    )

    projects: list[TailoredProject] = Field(
        default_factory=list
    )

    certifications: list[str] = Field(
        default_factory=list
    )

    keywords_added: list[str] = Field(
        default_factory=list
    )

    changes_summary: list[str] = Field(
        default_factory=list
    )


# =========================================================
# EMAIL CLASSIFICATION
# =========================================================

class RecruitmentEmailResult(BaseModel):

    category: Literal[
        "application_confirmation",
        "assessment",
        "interview",
        "rejection",
        "offer",
        "recruiter_contact",
        "other",
    ]

    company_name: str | None = None

    job_title: str | None = None

    application_status: str | None = None

    requires_action: bool = False

    action_deadline: str | None = None

    summary: str

    confidence: float = Field(
        ge=0,
        le=1,
    )