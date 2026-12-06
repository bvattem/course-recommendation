from fastapi import APIRouter, HTTPException, Request

from app.models.schemas import (
    HealthResponse,
    RecommendationResponse,
    SearchRequest,
    SearchResponse,
    SimilarRequest,
    SimilarResponse,
    UserHistoryEvent,
    UserProfile,
)
from app.services.recommendation_engine import RecommendationEngine
from app.services.user_interaction_store import (
    UserInteractionStore,
    normalize_course_code,
    normalize_user_id,
)

router = APIRouter(tags=["recommendations"])


@router.post("/recommend", response_model=RecommendationResponse)
def recommend_courses(payload: UserProfile, request: Request) -> RecommendationResponse:
    engine: RecommendationEngine = request.app.state.recommendation_engine
    store: UserInteractionStore = request.app.state.user_interaction_store

    normalized_user_id = normalize_user_id(payload.user_id)
    stored_history = store.get_active_user_history(normalized_user_id)
    merged_history = _merge_history_events(stored_history, payload.user_history)

    profile_for_recommendation = payload.model_copy(
        update={
            "user_id": normalized_user_id,
            "user_history": merged_history,
        }
    )

    recommendations, cache_hit = engine.recommend(profile_for_recommendation)

    return RecommendationResponse(
        user_id=normalized_user_id,
        total_candidates=engine.total_courses,
        returned_count=len(recommendations),
        cache_hit=cache_hit,
        recommendations=recommendations,
    )


@router.post("/search", response_model=SearchResponse)
def search_courses(payload: SearchRequest, request: Request) -> SearchResponse:
    engine: RecommendationEngine = request.app.state.recommendation_engine
    normalized_query = " ".join(payload.query.split()).strip()
    if not normalized_query:
        raise HTTPException(status_code=422, detail="Query must contain non-whitespace text.")
    results = engine.search(query=normalized_query, top_n=payload.top_n)

    return SearchResponse(
        query=normalized_query,
        total_candidates=engine.total_courses,
        returned_count=len(results),
        results=results,
    )


@router.post("/recommend-similar", response_model=SimilarResponse)
def recommend_similar_courses(payload: SimilarRequest, request: Request) -> SimilarResponse:
    engine: RecommendationEngine = request.app.state.recommendation_engine
    normalized_course_id = normalize_course_code(payload.course_id)
    if not normalized_course_id:
        raise HTTPException(status_code=422, detail="course_id must contain non-whitespace text.")

    try:
        results = engine.recommend_similar(course_id=normalized_course_id, top_n=payload.top_n)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    return SimilarResponse(
        course_id=normalized_course_id,
        total_candidates=engine.total_courses,
        returned_count=len(results),
        results=results,
    )


@router.get("/health", response_model=HealthResponse)
def health_check(request: Request) -> HealthResponse:
    engine: RecommendationEngine = request.app.state.recommendation_engine
    return HealthResponse(status="ok", loaded_courses=engine.total_courses)


def _merge_history_events(
    stored_events: list[UserHistoryEvent],
    request_events: list[UserHistoryEvent],
) -> list[UserHistoryEvent]:
    merged: dict[str, str] = {}

    for event in stored_events:
        normalized_code = normalize_course_code(event.course_code)
        if normalized_code:
            merged[normalized_code] = event.event_type

    for event in request_events:
        normalized_code = normalize_course_code(event.course_code)
        if normalized_code:
            merged[normalized_code] = event.event_type

    return [
        UserHistoryEvent(course_code=course_code, event_type=event_type)
        for course_code, event_type in merged.items()
    ]
