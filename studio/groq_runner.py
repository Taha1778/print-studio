"""Text and JSON inference for an isolated Groq pilot."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def generate(prompt, timeout=30):
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is required")
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": "Return a single JSON object."},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "low",
        "max_completion_tokens": 1024,
    }
    request = Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            completion = json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Groq request failed (HTTP {error.code})") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Groq connection failed or timed out") from None
    try:
        result = json.loads(completion["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError("Groq returned an unreadable draft") from None
    if not isinstance(result, dict):
        raise RuntimeError("Groq returned a draft that is not a JSON object")
    return result, completion.get("usage", {})


if __name__ == "__main__":
    import sys

    try:
        draft, usage = generate(sys.stdin.read())
        print(json.dumps({"draft": draft, "usage": usage}))
    except RuntimeError as error:
        sys.exit(str(error))
