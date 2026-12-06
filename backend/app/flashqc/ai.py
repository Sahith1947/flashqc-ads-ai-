"""One place for calls to the language model.

AI is used only to read and write words: summarise a website, suggest a
category, draft ad copy, explain numbers that code already computed. It never
decides spend or pauses ads. Every caller has a rules-based fallback, so the
product works with no key and in demo mode.
"""
import json
import logging
import os

log = logging.getLogger("flashqc.ai")


def available(is_demo: bool = False) -> bool:
    return bool(os.getenv("GEMINI_API_KEY")) and not is_demo


def json_call(prompt: str, is_demo: bool = False) -> dict | None:
    """Ask the model for a JSON object. Returns None on any failure; callers
    fall back to rules. Prompt text includes client website text, so it is
    never logged."""
    if not available(is_demo):
        return None
    try:
        import google.generativeai as genai
        genai.configure(api_key=os.environ["GEMINI_API_KEY"])
        model = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                                      generation_config={"response_mime_type": "application/json", "temperature": 0.4})
        text = model.generate_content(prompt).text
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
        return data if isinstance(data, dict) else None
    except Exception as exc:  # noqa: BLE001
        log.warning("AI call failed: %s", type(exc).__name__)
        return None


def strings(v, limit: int, max_len: int) -> list[str]:
    """Clean a model-returned list of short strings."""
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        if isinstance(x, str) and x.strip():
            out.append(" ".join(x.split())[:max_len])
    return list(dict.fromkeys(out))[:limit]
