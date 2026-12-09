from app.api.LLM.client import gemini_client
from app.api.LLM.prompt_manager import get_prompt, SYSTEM_INSTRUCTIONS
from app.api.LLM.schemas import RecruitmentEmailResult


async def classify_recruitment_email(
    subject: str,
    body: str,
) -> RecruitmentEmailResult:
    """
    Classify recruitment-related emails and extract
    application status, deadlines and required actions.
    """

    if not subject and not body:
        raise ValueError("Email subject and body cannot both be empty.")

    prompt = get_prompt(
        "email_classification",
        email_subject=subject or "",
        email_body=body or "",
    )

    result = await gemini_client.generate_json(
        prompt=prompt,
        system_instruction=SYSTEM_INSTRUCTIONS,
    )

    return RecruitmentEmailResult.model_validate(result)