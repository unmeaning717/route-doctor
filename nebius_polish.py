"""Optional Nebius Token Factory polish layer for Route Doctor.

The deterministic diagnosis in diagnose.py is the source of truth.
When NEBIUS_API_KEY is set, this module asks a model served by
Nebius Token Factory (OpenAI-compatible API) to rewrite the verdict
in natural Chinese without changing any fact. Any failure falls
back to the original text, so the agent never depends on the LLM.
"""
import json
import os
import urllib.request

BASE_URL = os.environ.get(
    "NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1"
).rstrip("/")
MODEL = os.environ.get("NEBIUS_MODEL", "meta-llama/Meta-Llama-3.1-8B-Instruct-fast")


def polish(verdict_text: str, timeout: float = 8.0) -> str:
    api_key = os.environ.get("NEBIUS_API_KEY")
    if not api_key:
        return verdict_text
    payload = {
        "model": MODEL,
        "temperature": 0.3,
        "messages": [
            {
                "role": "system",
                "content": "把下面的网络诊断结论改写成自然、简洁的中文。"
                "不得改变任何数字、结论分类和下一步建议，不得添加原文没有的信息。",
            },
            {"role": "user", "content": verdict_text},
        ],
    }
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"].strip()
        return text or verdict_text
    except Exception:
        return verdict_text
