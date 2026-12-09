import logging
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
    Query
)
import os
from uuid import UUID
from app.api.MW.jobpilot.services.resume_generation_service import generate_tailored_resume
from app.api.LLM.schemas import ExtractedJob
from app.api.MW.jobpilot.services.job_matching_service import (
    save_job_match,
)
from datetime import date

from app.api.MW.jobpilot.services.job_discovery_service import (
    discover_jobs,
)
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.MW.auth.service import require_permissions
from app.api.MW.jobpilot.services.discovery_persistence_service import (
    build_discovery_cache_key,
    get_cached_discovery,
    persist_discovery_run,
)
from app.api.MW.jobpilot.models.schemas import (
    CandidateJobRequest,
    EmailClassificationRequest,
    JobDescriptionRequest,
    ResumeTailoringRequest,
)

from app.api.MW.jobpilot.models.career_schemas import CareerProfile

from app.api.MW.jobpilot.services.career_service import (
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
from app.api.MW.jobpilot.models.job_schemas import (
    JobImportRequest,
    JobListResponse,
    JobStatusUpdateRequest,
)

from app.api.MW.jobpilot.services.job_ingestion_service import (
    ingest_job,
)

from app.api.MW.jobpilot.services.job_service import (
    get_job_by_id,
    list_user_jobs,
    update_user_job,
)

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
    Execute an AI operation and translate provider errors
    into safe HTTP responses.

    Existing HTTPExceptions are preserved so that service
    validation errors retain their original status codes.
    """

    try:
        return await operation()

    except HTTPException:
        raise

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
            detail=(
                "The AI provider returned data "
                "in an unexpected format."
            ),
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

def get_auto_tailor_threshold() -> int:
    """
    Read the automatic resume-tailoring eligibility threshold.
    Defaults to 70.
    """

    raw_value = os.getenv(
        "JOBPILOT_AUTO_TAILOR_THRESHOLD",
        "70",
    )

    try:
        threshold = int(raw_value)
    except ValueError:
        logger.warning(
            "Invalid JOBPILOT_AUTO_TAILOR_THRESHOLD. Using 70."
        )
        threshold = 70

    return max(0, min(100, threshold))

# =========================================================
# PERSISTENT JOB MATCHING
# =========================================================
@router.post("/jobs/{job_id}/match")
async def match_saved_job(
    job_id: str,
    force: bool = Query(default=False),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    user_id = str(user["id"])

    try:
        job_id = str(UUID(job_id))
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid job ID.",
        ) from exc

    job_record = get_job_by_id(
        db=db,
        user_id=user_id,
        job_id=job_id,
    )

    if not job_record:
        raise HTTPException(
            status_code=404,
            detail="Job not found in your discovered jobs.",
        )

    # Retrieve the complete Career Profile record.
    career_record = get_career_profile(db, user_id)

    if not career_record:
        raise HTTPException(
            status_code=409,
            detail="Complete your Career Profile before matching jobs.",
        )

    candidate_profile = career_record.get("profile")

    if not isinstance(candidate_profile, dict) or not candidate_profile:
        raise HTTPException(
            status_code=409,
            detail="Your Career Profile is incomplete.",
        )

    profile_updated_at = career_record.get("updated_at")

    if not profile_updated_at:
        raise HTTPException(
            status_code=409,
            detail="Career Profile timestamp is unavailable.",
        )

    threshold = get_auto_tailor_threshold()

    cached_result = job_record.get("match_result")
    cached_profile_updated_at = job_record.get(
        "match_profile_updated_at"
    )

    # PostgreSQL JSONB is normally returned as a dictionary.
    # Do not reuse a cached result if the profile has changed.
    profile_is_current = (
        cached_profile_updated_at is not None
        and cached_profile_updated_at == profile_updated_at
    )

    if (
        not force
        and profile_is_current
        and isinstance(cached_result, dict)
        and cached_result
        and job_record.get("match_score") is not None
    ):
        cached_score = int(job_record["match_score"])

        eligible = (
            cached_score >= threshold
            and cached_result.get("recommendation")
            in ["strong_match", "good_match"]
        )

        return {
            "success": True,
            "cached": True,
            "job_id": job_id,
            "match": cached_result,
            "auto_tailoring": {
                "eligible": eligible,
                "threshold": threshold,
                "status": job_record.get(
                    "tailoring_status",
                    "not_started",
                ),
            },
        }

    extracted_data = job_record.get("extracted_data")

    if not isinstance(extracted_data, dict):
        extracted_data = {}

    job_payload = {
        **extracted_data,
        "job_title": job_record.get("job_title"),
        "company_name": job_record.get("company_name"),
        "location": job_record.get("location"),
        "employment_type": job_record.get("employment_type"),
        "experience_min": job_record.get("experience_min"),
        "experience_max": job_record.get("experience_max"),
        "salary_min": job_record.get("salary_min"),
        "salary_max": job_record.get("salary_max"),
        "currency": job_record.get("currency"),
        "description": job_record.get("description"),
    }

    try:
        extracted_job = ExtractedJob.model_validate(job_payload)

    except ValidationError as exc:
        logger.exception("Stored job data could not be validated.")

        raise HTTPException(
            status_code=422,
            detail="This job does not contain valid extracted information.",
        ) from exc

    result = await execute_llm(
        lambda: match_candidate_to_job(
            candidate_profile=candidate_profile,
            job=extracted_job,
        )
    )

    match_data = result.model_dump()

    save_job_match(
        db=db,
        user_id=user_id,
        job_id=job_id,
        match_result=match_data,
        profile_updated_at=profile_updated_at,
    )

    eligible = (
        match_data["match_score"] >= threshold
        and match_data["recommendation"]
        in ["strong_match", "good_match"]
    )

    return {
        "success": True,
        "cached": False,
        "job_id": job_id,
        "match": match_data,
        "auto_tailoring": {
            "eligible": eligible,
            "threshold": threshold,
            "status": "not_started",
        },
    }    

# =========================================================
# JOB DISCOVERY AND PERSISTENCE
# =========================================================

@router.post(
    "/jobs/import",
    status_code=status.HTTP_201_CREATED,
)
def import_job(
    payload: JobImportRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    result = ingest_job(
        db=db,
        user_id=str(user["id"]),
        payload=payload,
    )

    return {
        "success": True,
        **result,
    }


@router.get(
    "/jobs",
    response_model=JobListResponse,
)
def read_jobs(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    saved_only: bool = Query(default=False),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    result = list_user_jobs(
        db=db,
        user_id=str(user["id"]),
        limit=limit,
        offset=offset,
        saved_only=saved_only,
    )

    return {
        "success": True,
        **result,
    }


@router.get("/jobs/{job_id}")
def read_job(
    job_id: str,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    job = get_job_by_id(
        db=db,
        user_id=str(user["id"]),
        job_id=job_id,
    )

    if not job:
        raise HTTPException(
            status_code=404,
            detail="Job not found.",
        )

    return {
        "success": True,
        "job": job,
    }


@router.patch("/jobs/{job_id}")
def update_job(
    job_id: str,
    payload: JobStatusUpdateRequest,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(
        exclude_unset=True,
    )

    if not changes:
        raise HTTPException(
            status_code=422,
            detail="Provide at least one field to update.",
        )

    job = update_user_job(
        db=db,
        user_id=str(user["id"]),
        job_id=job_id,
        **changes,
    )

    return {
        "success": True,
        "job": job,
    }
    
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
# =========================================================
# AUTOMATIC TAILORED RESUME GENERATION
# =========================================================

@router.post("/jobs/{job_id}/tailor")
async def generate_job_tailored_resume(
    job_id: str,
    force: bool = Query(default=False),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    result = await execute_llm(
        lambda: generate_tailored_resume(
            db=db,
            user_id=str(user["id"]),
            job_id=job_id,
            match_threshold=get_auto_tailor_threshold(),
            force=force,
        )
    )

    return {
        "success": True,
        "resume": result,
    }
# =========================================================
# PUBLIC JOB DISCOVERY
# =========================================================

@router.get("/discover")
async def discover_public_jobs(
    posted_after: date = Query(...),
    posted_before: date = Query(...),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    career_record = get_career_profile(
        db,
        str(user["id"]),
    )

    if not career_record:
        raise HTTPException(
            status_code=409,
            detail="Complete your Career Profile first.",
        )

    profile = career_record.get("profile")

    if not isinstance(profile, dict):
        raise HTTPException(
            status_code=409,
            detail="Career Profile is incomplete.",
        )

    return await discover_jobs(
        profile=profile,
        posted_after=posted_after,
        posted_before=posted_before,
    )
# =========================================================
# PUBLIC JOB DISCOVERY
# =========================================================

@router.get("/discover")
async def discover_public_jobs(
    posted_after: date = Query(...),
    posted_before: date = Query(...),

    force_refresh: bool = Query(
        default=False
    ),

    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),

    db: Session = Depends(get_db),
):

    if posted_after > posted_before:
        raise HTTPException(
            status_code=422,
            detail="Start date cannot be after end date.",
        )

    user_id = str(user["id"])

    # -----------------------------------------------------
    # Career profile
    # -----------------------------------------------------

    career_record = get_career_profile(
        db,
        user_id,
    )

    if not career_record:
        raise HTTPException(
            status_code=409,
            detail="Complete your Career Profile first.",
        )

    profile = career_record.get("profile")

    if not isinstance(profile, dict):
        raise HTTPException(
            status_code=409,
            detail="Career Profile is incomplete.",
        )

    profile_updated_at = career_record.get(
        "updated_at"
    )

    # -----------------------------------------------------
    # Cache key
    # -----------------------------------------------------

    cache_key = build_discovery_cache_key(
        profile=profile,
        profile_updated_at=profile_updated_at,
        posted_after=posted_after,
        posted_before=posted_before,
    )

    # -----------------------------------------------------
    # Cache lookup
    # -----------------------------------------------------

    if not force_refresh:

        cached = get_cached_discovery(
            db=db,
            user_id=user_id,
            cache_key=cache_key,
        )

        if cached is not None:
            return cached

    # -----------------------------------------------------
    # Fresh SearXNG discovery
    # -----------------------------------------------------

    result = await discover_jobs(
        profile=profile,
        posted_after=posted_after,
        posted_before=posted_before,
    )

    # -----------------------------------------------------
    # Persist discovery results
    # -----------------------------------------------------

    return persist_discovery_run(
        db=db,
        user_id=user_id,
        profile_updated_at=profile_updated_at,
        posted_after=posted_after,
        posted_before=posted_before,
        cache_key=cache_key,
        result=result,
    )