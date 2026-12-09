from app.api.LLM.client import gemini_client
from app.api.LLM.prompt_manager import get_prompt, SYSTEM_INSTRUCTIONS
from app.api.LLM.schemas import ExtractedJob


async def extract_job_description(
    job_description: str,
) -> ExtractedJob:
    """
    Extract structured job information from an unstructured
    job description using Gemini.
    """

    if not job_description or not job_description.strip():
        raise ValueError("Job description cannot be empty.")

    prompt = get_prompt(
        "job_extraction",
        job_description=job_description.strip(),
    )

    result = await gemini_client.generate_json(
        prompt=prompt,
        system_instruction=SYSTEM_INSTRUCTIONS,
    )

    return ExtractedJob.model_validate(result)