import logging

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.MW.auth.service import require_permissions

from app.api.MW.jobpilot.models.schemas import (
    CandidateJobRequest,
    EmailClassificationRequest,
    JobDescriptionRequest,
    ResumeTailoringRequest,
)

from app.api.MW.jobpilot.models.career_schemas import CareerProfile

from MW.AI_VIDEO_PLATFORM.backend.app.api.MW.jobpilot.services.career_service import (
    get_career_profile,
    save_career_profile,
)

from app.api.MW.jobpilot.service import (
    delete_original_resume,
    delete_tailored_resume,
    get_original_resume,
    list_tailored_resumes,
    put_original_resume,
    put_tailored_resume,
)

from app.api.LLM.client import (
    LLMConfigurationError,
    LLMProviderError,
    LLMResponseError,
)

from app.api.LLM.job.extractor import (
    extract_job_description,
)

from app.api.LLM.job.matcher import (
    match_candidate_to_job,
)

from app.api.LLM.job.skill_analyzer import (
    analyze_skill_gaps,
)

from app.api.LLM.resume.tailor import (
    tailor_resume,
)

from app.api.LLM.email.classifier import (
    classify_recruitment_email,
)

from app.db.session import get_db


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/jobpilot",
    tags=["JobPilot"],
)


# =========================================================
# AI ERROR HANDLING
# =========================================================

async def execute_llm(operation):
    """
    Execute an LLM operation and translate provider errors
    into safe HTTP responses.
    """

    try:
        return await operation()

    except LLMConfigurationError as exc:
        logger.error(
            "JobPilot Gemini configuration error: %s",
            exc,
        )

        raise HTTPException(
            status_code=503,
            detail="The AI service is not configured.",
        ) from exc

    except LLMProviderError as exc:
        logger.exception(
            "JobPilot Gemini provider error"
        )

        raise HTTPException(
            status_code=502,
            detail="The AI provider could not process the request.",
        ) from exc

    except LLMResponseError as exc:
        logger.exception(
            "Invalid Gemini response"
        )

        raise HTTPException(
            status_code=502,
            detail="The AI provider returned an invalid response.",
        ) from exc

    except ValidationError as exc:
        logger.exception(
            "AI output validation failed"
        )

        raise HTTPException(
            status_code=502,
            detail="The AI provider returned data in an unexpected format.",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Unexpected JobPilot AI error"
        )

        raise HTTPException(
            status_code=500,
            detail="An unexpected AI processing error occurred.",
        ) from exc


# =========================================================
# CAREER PROFILE RESOLUTION
# =========================================================

def get_required_candidate_profile(
    db: Session,
    user_id: str,
) -> dict:
    """
    Retrieve the authenticated user's saved Career Profile.

    The client cannot provide or override candidate information.
    """

    record = get_career_profile(
        db,
        user_id,
    )

    if not record:
        raise HTTPException(
            status_code=409,
            detail=(
                "Complete your Career Profile before using "
                "AI job matching or resume tailoring."
            ),
        )

    profile = record.get("profile")

    if not isinstance(profile, dict):
        raise HTTPException(
            status_code=409,
            detail="Your Career Profile is incomplete.",
        )

    # Check whether the profile contains meaningful information.
    meaningful_fields = [
        "full_name",
        "professional_title",
        "professional_summary",
        "current_company",
        "current_role",
        "skills",
        "tools_and_technologies",
        "experience",
        "projects",
        "education",
        "certifications",
    ]

    has_profile_data = any(
        profile.get(field)
        for field in meaningful_fields
    )

    if not has_profile_data:
        raise HTTPException(
            status_code=409,
            detail=(
                "Your Career Profile is empty. "
                "Add your experience, skills, or professional "
                "details before continuing."
            ),
        )

    return profile


# =========================================================
# JOB DESCRIPTION ANALYSIS
# =========================================================

@router.post("/jobs/analyze")
async def analyze_job_description(
    payload: JobDescriptionRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
):
    result = await execute_llm(
        lambda: extract_job_description(
            payload.job_description
        )
    )

    return {
        "success": True,
        "analysis": result.model_dump(),
    }


# =========================================================
# CANDIDATE JOB MATCHING
# =========================================================

@router.post("/jobs/match")
async def match_job(
    payload: CandidateJobRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    candidate_profile = get_required_candidate_profile(
        db,
        str(user["id"]),
    )

    result = await execute_llm(
        lambda: match_candidate_to_job(
            candidate_profile=candidate_profile,
            job=payload.job,
        )
    )

    return {
        "success": True,
        "match": result.model_dump(),
    }


# =========================================================
# SKILL GAP ANALYSIS
# =========================================================

@router.post("/jobs/skill-gaps")
async def get_skill_gaps(
    payload: CandidateJobRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    candidate_profile = get_required_candidate_profile(
        db,
        str(user["id"]),
    )

    result = await execute_llm(
        lambda: analyze_skill_gaps(
            candidate_profile=candidate_profile,
            job=payload.job,
        )
    )

    return {
        "success": True,
        "skill_gaps": result.model_dump(),
    }


# =========================================================
# RESUME TAILORING CONTENT
# =========================================================

@router.post("/resumes/tailor")
async def generate_tailored_resume_content(
    payload: ResumeTailoringRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    candidate_profile = get_required_candidate_profile(
        db,
        str(user["id"]),
    )

    result = await execute_llm(
        lambda: tailor_resume(
            candidate_profile=candidate_profile,
            job=payload.job,
        )
    )

    return {
        "success": True,
        "tailored_resume": result.model_dump(),
    }


# =========================================================
# RECRUITMENT EMAIL CLASSIFICATION
# =========================================================

@router.post("/emails/classify")
async def classify_email(
    payload: EmailClassificationRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
):
    result = await execute_llm(
        lambda: classify_recruitment_email(
            subject=payload.subject,
            body=payload.body,
        )
    )

    return {
        "success": True,
        "classification": result.model_dump(),
    }


# =========================================================
# ORIGINAL RESUME MANAGEMENT
# =========================================================

@router.get("/resume")
def read_original_resume(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return {
        "resume": get_original_resume(
            db,
            str(user["id"]),
        )
    }


@router.post(
    "/resume",
    status_code=status.HTTP_200_OK,
)
async def upload_original_resume(
    file: UploadFile = File(...),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return {
        "resume": await put_original_resume(
            db,
            str(user["id"]),
            file,
        )
    }


@router.delete("/resume")
def remove_original_resume(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return delete_original_resume(
        db,
        str(user["id"]),
    )


# =========================================================
# TAILORED RESUME FILE MANAGEMENT
# =========================================================

@router.get("/resumes/tailored")
def read_tailored_resumes(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return {
        "resumes": list_tailored_resumes(
            db,
            str(user["id"]),
        )
    }


@router.post(
    "/resumes/tailored",
    status_code=status.HTTP_201_CREATED,
)
async def upload_tailored_resume(
    file: UploadFile = File(...),
    company_name: str = Form(...),
    job_id: str = Form(...),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return {
        "resume": await put_tailored_resume(
            db,
            str(user["id"]),
            file,
            company_name,
            job_id,
        )
    }


@router.delete("/resumes/tailored/{resume_id}")
def remove_tailored_resume(
    resume_id: str,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return delete_tailored_resume(
        db,
        str(user["id"]),
        resume_id,
    )


# =========================================================
# CAREER PROFILE
# =========================================================

@router.get("/career-profile")
def read_career_profile(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    profile = get_career_profile(
        db,
        str(user["id"]),
    )

    return {
        "success": True,
        "profile": profile,
    }


@router.put("/career-profile")
def update_career_profile(
    payload: CareerProfile,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    profile = save_career_profile(
        db,
        str(user["id"]),
        payload,
    )

    return {
        "success": True,
        "message": "Career profile saved successfully.",
        "profile": profile,
    }