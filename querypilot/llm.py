"""The Gemini chat model, reduced to a function from messages to text."""

from collections.abc import Callable

LLM = Callable[[list[tuple[str, str]]], str]


class ModelUnavailable(Exception):
    """Gemini did not answer: overloaded, out of quota, or slow."""


class KeyRejected(ModelUnavailable):
    """The API key is wrong or was deleted, so trying again will not help."""


def gemini(
    model: str, api_key: str, fallback: str | None = None, thinking: str | None = None
) -> LLM:
    """Ask `model`. If that call fails, ask `fallback` once before giving up.

    `thinking` is low, medium or high. Left out, flash-lite answers without reasoning
    first, which is quick and enough for a small database.
    """
    from langchain_core.exceptions import ModelAuthenticationError
    from langchain_core.output_parsers import StrOutputParser
    from langchain_google_genai import ChatGoogleGenerativeAI

    def chat(name: str):
        # Fail fast: a second model answers sooner than a busy one recovers.
        options = {"thinking_level": thinking, "timeout": 90} if thinking else {"timeout": 20}
        return ChatGoogleGenerativeAI(model=name, google_api_key=api_key, max_retries=1, **options)

    chain = chat(model)
    if fallback and fallback != model:
        chain = chain.with_fallbacks([chat(fallback)])
    chain = chain | StrOutputParser()

    def ask(messages: list[tuple[str, str]]) -> str:
        try:
            return chain.invoke(messages)
        except ModelAuthenticationError as error:
            raise KeyRejected(str(error)) from error
        except Exception as error:
            raise ModelUnavailable(str(error)) from error

    return ask
