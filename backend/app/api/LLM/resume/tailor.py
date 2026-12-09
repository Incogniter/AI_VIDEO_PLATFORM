import json

from app.api.LLM.client import gemini_client
from app.api.LLM.prompt_manager import get_prompt, SYSTEM_INSTRUCTIONS
from app.api.LLM.schemas import (
    ExtractedJob,
    TailoredResumeContent,
)


async def tailor_resume(
    candidate_profile: dict,
    job: ExtractedJob,
) -> TailoredResumeContent:
    """
    Generate job-specific resume content using the candidate's
    actual career information.

    Important:
    - Do not invent experience.
    - Do not fabricate projects or certifications.
    - Preserve employer names and employment dates.
    - Only improve wording and relevance.
    """

    if not candidate_profile:
        raise ValueError("Candidate profile cannot be empty.")

    prompt = get_prompt(
        "resume_tailoring",
        candidate_profile=json.dumps(candidate_profile, ensure_ascii=False),
        job_description=job.model_dump_json(),
    )

    result = await gemini_client.generate_json(
        prompt=prompt,
        system_instruction=SYSTEM_INSTRUCTIONS,
    )

    return TailoredResumeContent.model_validate(result)