"""The Gemini chat model, reduced to a function from messages to text."""

from collections.abc import Callable

LLM = Callable[[list[tuple[str, str]]], str]


def gemini(model: str, api_key: str) -> LLM:
    from langchain_core.output_parsers import StrOutputParser
    from langchain_google_genai import ChatGoogleGenerativeAI

    chat = ChatGoogleGenerativeAI(model=model, google_api_key=api_key, max_retries=4, timeout=60)
    return (chat | StrOutputParser()).invoke
