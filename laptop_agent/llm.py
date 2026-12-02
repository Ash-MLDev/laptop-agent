from openai import OpenAI

from laptop_agent.config import EMBED_MODEL, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY, timeout=180)

def chat(messages: list[dict], tools:list[dict] | None = None):
    params = {"model": LLM_MODEL, "messages":messages, "temperature": 0}
    if tools:
        params["tools"] = tools
    response = client.chat.completions.create(**params)
    return response.choices[0].message

def embed(texts: list[str]) -> list[list[float]]:
    response = client.embeddings.create(model=EMBED_MODEL, input=texts)
    return [item.embedding for item in response.data]