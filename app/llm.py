"""Small Gemini REST client: embeddings and streaming chat, with retry and fallback."""
import json
import re
import time
from collections.abc import Iterator

import httpx

from . import config


class LLMError(Exception):
    pass


def _headers() -> dict:
    if not config.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not set. Add it in your environment variables.")
    return {"x-goog-api-key": config.GEMINI_API_KEY}


def _friendly(status: int, body: str) -> str:
    if status == 429:
        return "Gemini free-tier rate limit reached. Wait a minute and try again."
    if status in (401, 403) or "API_KEY_INVALID" in body or "API key not valid" in body:
        return "Gemini rejected the API key. Check GEMINI_API_KEY."
    if status == 404:
        return "Gemini model not found. Update CHAT_MODEL or EMBED_MODEL."
    try:
        detail = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = body[:200]
    return f"Gemini error {status}: {detail}"


def _post(path: str, payload: dict, attempts: int = 5) -> dict:
    for attempt in range(attempts):
        try:
            r = httpx.post(f"{config.GEMINI_BASE_URL}/{path}", json=payload, headers=_headers(), timeout=90)
        except httpx.HTTPError as exc:
            if attempt == attempts - 1:
                raise LLMError(f"Could not reach Gemini: {exc}") from exc
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code not in (429, 500, 502, 503) or attempt == attempts - 1:
            raise LLMError(_friendly(r.status_code, r.text))
        hint = re.search(r'"retryDelay":\s*"(\d+)', r.text)
        time.sleep(min(int(hint.group(1)) + 1 if hint else 2 ** (attempt + 1), 65))
    raise LLMError("Gemini request failed.")


def _embed(texts: list[str]) -> list[list[float]]:
    model = f"models/{config.EMBED_MODEL}"
    requests = [{"model": model, "content": {"parts": [{"text": t}]},
                 "outputDimensionality": config.EMBED_DIM} for t in texts]
    data = _post(f"{model}:batchEmbedContents", {"requests": requests})
    vectors = [e["values"] for e in data.get("embeddings", [])]
    if len(vectors) != len(texts):
        raise LLMError("Gemini returned an unexpected number of embeddings.")
    return vectors


def embed_documents(title: str, texts: list[str], on_progress=None, batch: int = 20) -> list[list[float]]:
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch):
        vectors += _embed([f"title: {title} | text: {t}" for t in texts[i:i + batch]])
        if on_progress:
            on_progress(len(vectors), len(texts))
    return vectors


def embed_queries(queries: list[str]) -> list[list[float]]:
    return _embed([f"task: search result | query: {q}" for q in queries])


def stream_chat(system: str, history: list[dict], prompt: str) -> Iterator[str]:
    contents = [{"role": "model" if m["role"] == "assistant" else "user",
                 "parts": [{"text": m["content"]}]} for m in history]
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    payload = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents}

    error = "Gemini request failed."
    for model in dict.fromkeys([config.CHAT_MODEL, config.FALLBACK_MODEL]):
        sent = False
        url = f"{config.GEMINI_BASE_URL}/models/{model}:streamGenerateContent?alt=sse"
        try:
            with httpx.stream("POST", url, json=payload, headers=_headers(), timeout=120) as r:
                if r.status_code != 200:
                    error = _friendly(r.status_code, r.read().decode(errors="replace"))
                    if r.status_code in (404, 429, 500, 502, 503):
                        continue  # try the fallback model
                    raise LLMError(error)
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    event = json.loads(line[5:])
                    for candidate in event.get("candidates", []):
                        for part in candidate.get("content", {}).get("parts", []):
                            if part.get("text") and not part.get("thought"):
                                sent = True
                                yield part["text"]
        except httpx.HTTPError as exc:
            error = f"Connection to Gemini failed: {exc}"
            if sent:
                raise LLMError(error) from exc
            continue
        if sent:
            return
        error = "Gemini returned an empty answer. Try rephrasing the question."
    raise LLMError(error)
