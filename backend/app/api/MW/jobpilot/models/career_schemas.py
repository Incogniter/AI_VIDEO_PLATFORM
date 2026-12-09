from typing import Any
from pydantic import BaseModel, ConfigDict, Field,model_validator


class ExperienceItem(BaseModel):
    company: str = Field(min_length=1, max_length=150)
    role: str = Field(min_length=1, max_length=150)

    employment_type: str | None = None

    start_date: str | None = None
    end_date: str | None = None

    location: str | None = None

    description: str | None = Field(
        default=None,
        max_length=5000,
    )

    responsibilities: list[str] = Field(
        default_factory=list,
        max_length=30,
    )

    technologies: list[str] = Field(
        default_factory=list,
        max_length=50,
    )

    model_config = ConfigDict(extra="forbid")


class ProjectItem(BaseModel):
    name: str = Field(min_length=1, max_length=150)

    description: str | None = Field(
        default=None,
        max_length=3000,
    )

    technologies: list[str] = Field(
        default_factory=list,
        max_length=50,
    )

    achievements: list[str] = Field(
        default_factory=list,
        max_length=20,
    )

    project_url: str | None = None

    model_config = ConfigDict(extra="forbid")


class EducationItem(BaseModel):
    institution: str = Field(min_length=1, max_length=200)

    degree: str | None = None

    specialization: str | None = None

    start_year: str | None = None
    end_year: str | None = None

    grade: str | None = None

    model_config = ConfigDict(extra="forbid")


class CareerProfile(BaseModel):
    
    # Personal and professional identity
    full_name: str | None = None
    professional_title: str | None = None
    location: str | None = None
    professional_summary: str | None = Field(
        default=None,
        max_length=5000,
    )

    # Current career
    current_company: str | None = None
    current_role: str | None = None

    years_of_experience: float = Field(
        default=0,
        ge=0,
        le=60,
    )

    notice_period_days: int | None = Field(
        default=None,
        ge=0,
        le=365,
    )

    # Career preferences
    target_roles: list[str] = Field(
        default_factory=list,
        max_length=30,
    )

    preferred_locations: list[str] = Field(
        default_factory=list,
        max_length=30,
    )

    employment_types: list[str] = Field(
        default_factory=list,
        max_length=10,
    )

    work_modes: list[str] = Field(
        default_factory=list,
        max_length=10,
    )

    expected_salary_min: float | None = Field(
        default=None,
        ge=0,
    )

    expected_salary_max: float | None = Field(
        default=None,
        ge=0,
    )

    salary_currency: str = "INR"

    # Skills and technical capabilities
    skills: list[str] = Field(
        default_factory=list,
        max_length=150,
    )

    tools_and_technologies: list[str] = Field(
        default_factory=list,
        max_length=150,
    )

    # Career history
    experience: list[ExperienceItem] = Field(
        default_factory=list,
        max_length=30,
    )

    projects: list[ProjectItem] = Field(
        default_factory=list,
        max_length=50,
    )

    education: list[EducationItem] = Field(
        default_factory=list,
        max_length=20,
    )

    certifications: list[str] = Field(
        default_factory=list,
        max_length=50,
    )

    # External profiles
    links: dict[str, str] = Field(
        default_factory=dict,
        max_length=20,
    )

    model_config = ConfigDict(
        extra="forbid",
    )

    def validate_salary_range(self):
        if (
            self.expected_salary_min is not None
            and self.expected_salary_max is not None
            and self.expected_salary_min > self.expected_salary_max
        ):
            raise ValueError(
                "Minimum expected salary cannot exceed maximum salary."
            )

        return self
    @model_validator(mode="after")
    def check_salary_range(self):
        if (
            self.expected_salary_min is not None
            and self.expected_salary_max is not None
            and self.expected_salary_min > self.expected_salary_max
        ):
            raise ValueError(
                "Minimum expected salary cannot exceed maximum salary."
            )

        return self