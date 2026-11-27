import json

import httpx

from app import config


class LLMUnavailable(Exception):
    pass


def ask(prompt: str, schema: dict) -> dict:
    try:
        response = httpx.post(
            f"{config.OLLAMA_URL}/api/generate",
            json={
                "model": config.OLLAMA_MODEL,
                "prompt": prompt,
                "format": schema,
                "stream": False,
                "options": {"temperature": 0},
            },
            timeout=config.LLM_TIMEOUT,
        )
        response.raise_for_status()
        result = json.loads(response.json()["response"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise LLMUnavailable(str(exc)) from exc
    if not isinstance(result, dict):
        raise LLMUnavailable("unexpected response shape")
    return result
