"""Picks the worked examples closest in meaning to the question."""

from collections.abc import Callable

from querypilot.examples import EXAMPLES

Retriever = Callable[[str], list[dict]]


def build_retriever(k: int = 2) -> Retriever:
    if k == 0:
        return lambda question: []

    # Imported here because loading torch takes seconds and tests do not need it.
    from langchain_chroma import Chroma
    from langchain_huggingface import HuggingFaceEmbeddings

    # Only the question is embedded. Embedding the SQL too would match on syntax.
    store = Chroma.from_texts(
        texts=[e["question"] for e in EXAMPLES],
        embedding=HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2"),
        metadatas=EXAMPLES,
        ids=[str(i) for i in range(len(EXAMPLES))],
        collection_name="querypilot_examples",
    )
    return lambda question: [d.metadata for d in store.similarity_search(question, k=k)]
