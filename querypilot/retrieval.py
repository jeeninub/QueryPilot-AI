"""Picks the worked examples closest in meaning to the question."""

from collections.abc import Callable
from functools import cache

from querypilot.examples import EXAMPLES

Retriever = Callable[[str], list[dict]]


@cache
def embedding_model():
    """MiniLM, loaded once. Imported here because loading torch takes seconds."""
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2",
        encode_kwargs={"normalize_embeddings": True},
    )


def build_retriever(k: int = 2) -> Retriever:
    if k == 0:
        return lambda question: []

    from langchain_chroma import Chroma

    # Only the question is embedded. Embedding the SQL too would match on syntax.
    store = Chroma.from_texts(
        texts=[e["question"] for e in EXAMPLES],
        embedding=embedding_model(),
        metadatas=EXAMPLES,
        ids=[str(i) for i in range(len(EXAMPLES))],
        collection_name="querypilot_examples",
    )
    return lambda question: [d.metadata for d in store.similarity_search(question, k=k)]
