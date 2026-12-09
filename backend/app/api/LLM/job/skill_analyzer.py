import json

from app.api.LLM.client import gemini_client
from app.api.LLM.prompt_manager import get_prompt, SYSTEM_INSTRUCTIONS
from app.api.LLM.schemas import (
    ExtractedJob,
    SkillGapResult,
)


async def analyze_skill_gaps(
    candidate_profile: dict,
    job: ExtractedJob,
) -> SkillGapResult:
    """
    Identify existing, missing and transferable skills
    for a candidate relative to a job description.
    """

    if not candidate_profile:
        raise ValueError("Candidate profile cannot be empty.")

    prompt = get_prompt(
        "skill_analysis",
        candidate_profile=json.dumps(candidate_profile, ensure_ascii=False),
        job_description=job.model_dump_json(),
    )

    result = await gemini_client.generate_json(
        prompt=prompt,
        system_instruction=SYSTEM_INSTRUCTIONS,
    )

    return SkillGapResult.model_validate(result)