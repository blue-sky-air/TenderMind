"""Human review service."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.time import utcnow
from app.repositories import reviews as review_repo
from app.schemas.api import MatchReviewRequest
from app.schemas.matching import MatchResult


def review_match(
    session: Session,
    *,
    match_id: str,
    request: MatchReviewRequest,
    now: datetime | None = None,
) -> MatchResult:
    result = review_repo.review_match(
        session,
        match_id=match_id,
        request=request,
        now=now or utcnow(),
    )
    if result is None:
        raise NotFoundError("match_not_found", "未找到指定匹配结果")
    return result
