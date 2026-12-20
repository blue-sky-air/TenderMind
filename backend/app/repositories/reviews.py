"""Human review persistence helpers."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.repositories.analysis import get_match_row, match_to_schema
from app.schemas.api import MatchReviewRequest
from app.schemas.matching import MatchResult


def review_match(
    session: Session,
    *,
    match_id: str,
    request: MatchReviewRequest,
    now: datetime,
) -> MatchResult | None:
    row = get_match_row(session, match_id)
    if row is None:
        return None
    row.review_status = request.review_status.value
    row.review_note = request.review_note
    row.reviewed_at = now
    session.commit()
    return match_to_schema(row)
