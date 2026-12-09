import os
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    model: str
    base_url: str
    timeout: float
    max_output_tokens: int
    temperature: float


def get_llm_settings() -> LLMSettings:
    return LLMSettings(
        api_key=os.getenv("GEMINI_API_KEY", ""),
        model=os.getenv(
            "GEMINI_MODEL",
            "gemini-3.5-flash-lite",
        ),
        base_url=os.getenv(
            "GEMINI_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta",
        ).rstrip("/"),
        timeout=float(
            os.getenv("GEMINI_TIMEOUT", "120")
        ),
        max_output_tokens=int(
            os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "4096")
        ),
        temperature=float(
            os.getenv("GEMINI_TEMPERATURE", "0.2")
        ),
    )


llm_settings = get_llm_settings()