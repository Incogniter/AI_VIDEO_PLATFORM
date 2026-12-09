import json

from app.api.LLM.client import gemini_client
from app.api.LLM.prompt_manager import get_prompt, SYSTEM_INSTRUCTIONS
from app.api.LLM.schemas import (
    ExtractedJob,
    JobMatchResult,
)


async def match_candidate_to_job(
    candidate_profile: dict,
    job: ExtractedJob,
) -> JobMatchResult:
    """
    Compare a candidate's career profile against an extracted
    job description and return a structured match assessment.
    """

    if not candidate_profile:
        raise ValueError("Candidate profile cannot be empty.")

    prompt = get_prompt(
        "job_matching",
        candidate_profile=json.dumps(candidate_profile, ensure_ascii=False),
        job_description=job.model_dump_json(),
    )

    result = await gemini_client.generate_json(
        prompt=prompt,
        system_instruction=SYSTEM_INSTRUCTIONS,
    )

    return JobMatchResult.model_validate(result)