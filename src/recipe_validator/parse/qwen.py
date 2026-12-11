"""Qwen through Alibaba Model Studio's OpenAI-compatible API; answers are cached."""

import json
import os

from openai import OpenAI

from recipe_validator.cache import cache

client = OpenAI(
    base_url=os.environ.get(
        "QWEN_BASE_URL", "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
    ),
    api_key=os.environ.get("DASHSCOPE_API_KEY", "proxy-injected"),  # cloud proxy adds the key
    timeout=300,
)


@cache.memoize(tag="qwen")
def ask_json(model: str, system: str, user: str, schema: str = "") -> dict:
    """A JSON reply; with schema (a JSON Schema, as a string), one that matches it."""
    response_format = (
        {
            "type": "json_schema",
            "json_schema": {"name": "reply", "schema": json.loads(schema), "strict": True},
        }
        if schema
        else {"type": "json_object"}
    )
    reply = client.chat.completions.create(
        model=model,
        extra_body={"enable_thinking": False},
        response_format=response_format,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return json.loads(reply.choices[0].message.content)
