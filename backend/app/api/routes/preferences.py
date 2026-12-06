from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.models.schemas import (
    PreferenceActionRequest,
    PreferenceHistoryEvent,
    PreferenceHistoryResponse,
    USER_ID_PATTERN,
)
from app.services.recommendation_engine import RecommendationEngine
from app.services.user_interaction_store import (
    PreferenceEventType,
    StoreCapacityError,
    UserInteractionStore,
    normalize_course_code,
    normalize_user_id,
)

router = APIRouter(tags=["preferences"])


@router.post("/preferences/like", response_model=PreferenceHistoryResponse)
def like_course(payload: PreferenceActionRequest, request: Request) -> PreferenceHistoryResponse:
    return _record_preference(payload, request, "like")


@router.post("/preferences/dismiss", response_model=PreferenceHistoryResponse)
def dismiss_course(payload: PreferenceActionRequest, request: Request) -> PreferenceHistoryResponse:
    return _record_preference(payload, request, "dismiss")


@router.get("/preferences/history", response_model=PreferenceHistoryResponse)
def get_history(
    request: Request,
    user_id: str | None = Query(default=None, max_length=64, pattern=USER_ID_PATTERN),
) -> PreferenceHistoryResponse:
    store: UserInteractionStore = request.app.state.user_interaction_store
    return _build_history_response(store, user_id)


def _record_preference(
    payload: PreferenceActionRequest,
    request: Request,
    event_type: PreferenceEventType,
) -> PreferenceHistoryResponse:
    store: UserInteractionStore = request.app.state.user_interaction_store
    engine: RecommendationEngine = request.app.state.recommendation_engine

    course_code = normalize_course_code(payload.course_code)
    if not engine.has_course(course_code):
        # Only catalog courses can be stored, so the history file cannot be filled with junk codes.
        raise HTTPException(status_code=404, detail=f"Unknown course_code: {course_code}")

    try:
        store.record_event(payload.user_id, course_code, event_type)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except StoreCapacityError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error
    return _build_history_response(store, payload.user_id)


def _build_history_response(
    store: UserInteractionStore,
    user_id: str | None,
) -> PreferenceHistoryResponse:
    history = store.get_history(user_id)
    liked_courses, dismissed_courses = store.get_active_preference_sets(user_id)
    normalized_user_id = normalize_user_id(user_id)

    return PreferenceHistoryResponse(
        user_id=normalized_user_id,
        total_events=len(history),
        liked_courses=liked_courses,
        dismissed_courses=dismissed_courses,
        events=[
            PreferenceHistoryEvent(
                course_code=item.course_code,
                event_type=item.event_type,
                timestamp=item.timestamp,
            )
            for item in history
        ],
    )
