import json
import logging
from typing import Any

import httpx

from app.api.LLM.config import llm_settings


logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Base exception for LLM operations."""


class LLMConfigurationError(LLMError):
    """Raised when LLM configuration is missing."""


class LLMProviderError(LLMError):
    """Raised when the Gemini API fails."""


class LLMResponseError(LLMError):
    """Raised when Gemini returns an invalid response."""


class GeminiClient:

    def __init__(self):
        self.settings = llm_settings

    def _validate_configuration(self):

        if not self.settings.api_key:
            raise LLMConfigurationError(
                "GEMINI_API_KEY is not configured."
            )

        if not self.settings.model:
            raise LLMConfigurationError(
                "GEMINI_MODEL is not configured."
            )

    async def generate(
        self,
        prompt: str,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:

        self._validate_configuration()

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        url = (
            f"{self.settings.base_url}/models/"
            f"{self.settings.model}:generateContent"
        )

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.settings.api_key,
        }

        generation_config: dict[str, Any] = {
            "temperature": (
                temperature
                if temperature is not None
                else self.settings.temperature
            ),
            "maxOutputTokens": (
                max_output_tokens
                if max_output_tokens is not None
                else self.settings.max_output_tokens
            ),
        }

        if json_mode:
            generation_config["responseMimeType"] = (
                "application/json"
            )

        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt}
                    ],
                }
            ],
            "generationConfig": generation_config,
        }

        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [
                    {"text": system_instruction}
                ]
            }

        try:

            async with httpx.AsyncClient(
                timeout=self.settings.timeout
            ) as client:

                response = await client.post(
                    url,
                    headers=headers,
                    json=payload,
                )

            if response.is_error:
                logger.error(
                    "Gemini API error: status=%s body=%s",
                    response.status_code,
                    response.text[:1000],
                )

                raise LLMProviderError(
                    f"Gemini API returned HTTP "
                    f"{response.status_code}."
                )

            data = response.json()

            candidates = data.get("candidates", [])

            if not candidates:
                raise LLMResponseError(
                    "Gemini returned no candidates."
                )

            parts = (
                candidates[0]
                .get("content", {})
                .get("parts", [])
            )

            text_parts = [
                part["text"]
                for part in parts
                if isinstance(part.get("text"), str)
            ]

            if not text_parts:
                raise LLMResponseError(
                    "Gemini returned no text content."
                )

            return "\n".join(text_parts).strip()

        except httpx.TimeoutException as exc:

            logger.exception("Gemini request timed out.")

            raise LLMProviderError(
                "Gemini request timed out."
            ) from exc

        except httpx.RequestError as exc:

            logger.exception("Gemini connection failed.")

            raise LLMProviderError(
                "Unable to connect to Gemini."
            ) from exc

        except ValueError as exc:

            if isinstance(exc, LLMError):
                raise

            raise LLMResponseError(
                "Gemini returned invalid JSON."
            ) from exc

    async def generate_json(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float | None = None,
    ) -> dict:

        result = await self.generate(
            prompt=prompt,
            system_instruction=system_instruction,
            json_mode=True,
            temperature=temperature,
        )

        try:
            parsed = json.loads(result)

        except json.JSONDecodeError as exc:

            logger.error(
                "Gemini generated invalid JSON: %s",
                result[:1000],
            )

            raise LLMResponseError(
                "Gemini generated invalid JSON."
            ) from exc

        if not isinstance(parsed, dict):
            raise LLMResponseError(
                "Expected a JSON object from Gemini."
            )

        return parsed


gemini_client = GeminiClient()