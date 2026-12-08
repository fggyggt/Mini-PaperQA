from google import genai
from google.genai import errors, types

from config import MODELS, api_key, gemini_proxy

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768


def embed(client, texts: list[str], task: str) -> list[list[float]]:
    response = client.models.embed_content(
        model=EMBED_MODEL, contents=texts,
        config=types.EmbedContentConfig(task_type=task, output_dimensionality=EMBED_DIM),
    )
    return [item.values for item in response.embeddings or []]


def create_client() -> genai.Client:
    options = types.HttpOptions(
        timeout=30_000,  # SDK 的单位为毫秒
        client_args={"proxy": gemini_proxy(), "trust_env": False},
    )
    return genai.Client(api_key=api_key(), http_options=options)


def generate(client: genai.Client, prompt: str, *, language: str | None = None,
             json_output=False, json_schema=None) -> str:
    if language is not None and language not in {"中文", "English"}:
        raise ValueError("请选择中文或 English")
    options = types.GenerateContentConfig(
        system_instruction=(f"Write your response in {language}. Preserve source identifiers and formulas."
                            if language else None),
        response_mime_type="application/json" if json_output or json_schema else "text/plain",
        response_json_schema=json_schema,
    )
    # 每个候选模型最多尝试一次；全部失败时保留最后一个 SDK 错误。
    for index, model in enumerate(MODELS):
        try:
            result = client.models.generate_content(model=model, contents=prompt, config=options)
        except errors.APIError as exc:
            if exc.code not in {503, 429, 404} or index == len(MODELS) - 1:
                raise
            continue
        if not result.text:
            raise ValueError("模型返回了空文本")
        return result.text
    raise RuntimeError("没有配置对话模型")
