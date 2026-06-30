"""Hybrid retrieval over the brand's policy corpus.

Three retrievers — lexical (token overlap), vector (cosine over deterministic
embeddings), and structured (filter on clause applicability) — fused with
reciprocal-rank fusion. Pure-vector is explicitly avoided: lexical recall and
structured applicability matter as much as semantic similarity for short policy
clauses. pgvector is the production swap for the vector leg, behind this same
function signature.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from aftercare.models.policy_clause import PolicyClause
from aftercare.retrieval.embeddings import cosine, embed_text

RRF_K = 60


def _lexical_rank(query: str, clauses: list[PolicyClause]) -> list[uuid.UUID]:
    q = set(embed_terms(query))
    scored = []
    for c in clauses:
        terms = set(embed_terms(f"{c.title} {c.text}"))
        overlap = len(q & terms)
        scored.append((overlap, c.id))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [cid for score, cid in scored if score > 0]


def embed_terms(text: str) -> list[str]:
    import re

    return re.findall(r"[a-z0-9]{3,}", text.lower())


def _vector_rank(query: str, clauses: list[PolicyClause]) -> list[uuid.UUID]:
    qe = embed_text(query)
    scored = [(cosine(qe, c.embedding or []), c.id) for c in clauses]
    scored.sort(key=lambda t: t[0], reverse=True)
    return [cid for score, cid in scored if score > 0]


def _structured_rank(item_class: str | None, reason: str | None, clauses: list[PolicyClause]) -> list[uuid.UUID]:
    out = []
    for c in clauses:
        applies = c.applies_to or {}
        item_ok = (not applies.get("item_classes")) or (item_class in applies.get("item_classes", []))
        reason_ok = (not applies.get("reasons")) or (reason in applies.get("reasons", []))
        if item_ok and reason_ok:
            out.append(c.id)
    return out


def _rrf(ranklists: list[list[uuid.UUID]]) -> list[tuple[uuid.UUID, float]]:
    scores: dict[uuid.UUID, float] = {}
    for ranks in ranklists:
        for pos, cid in enumerate(ranks):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + pos + 1)
    return sorted(scores.items(), key=lambda t: t[1], reverse=True)


def retrieve_policy_clause(
    session: Session,
    tenant_id: uuid.UUID,
    query_text: str,
    item_class: str | None = None,
    reason: str | None = None,
) -> tuple[PolicyClause | None, float]:
    """Return the governing policy clause for a case, with its fused score."""

    clauses = list(session.scalars(select(PolicyClause).where(PolicyClause.tenant_id == tenant_id)))
    if not clauses:
        return None, 0.0

    # Structured applicability narrows the candidate set first — it is the
    # strongest signal of whether a clause governs this case. Lexical + vector
    # then rank *within* the eligible set (and break ties when several apply).
    eligible_ids = set(_structured_rank(item_class, reason, clauses))
    candidates = [c for c in clauses if c.id in eligible_ids] or clauses
    by_id = {c.id: c for c in candidates}

    fused = _rrf([_lexical_rank(query_text, candidates), _vector_rank(query_text, candidates)])
    if not fused:
        # No lexical/vector signal — fall back to the first structurally-eligible clause.
        return candidates[0], 0.0
    top_id, score = fused[0]
    return by_id.get(top_id, candidates[0]), round(score, 4)
