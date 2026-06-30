"""Retrieval subsystem."""

from aftercare.retrieval.embeddings import embed_text
from aftercare.retrieval.retriever import retrieve_policy_clause

__all__ = ["embed_text", "retrieve_policy_clause"]
