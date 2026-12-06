from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.courses import router as course_router
from app.api.routes.preferences import router as preference_router
from app.api.routes.recommendations import router as recommendation_router
from app.core.config import settings
from app.services.cache import TTLCache
from app.services.course_graph import CourseGraph
from app.services.course_repository import CourseRepository
from app.services.recommendation_engine import RecommendationEngine
from app.services.user_interaction_store import UserInteractionStore


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # The API uses no cookies or auth headers, so credentials are not needed.
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    repository = CourseRepository(settings.courses_path)
    cache = TTLCache(ttl_seconds=settings.cache_ttl_seconds, max_entries=settings.cache_max_entries)
    interaction_store = UserInteractionStore(
        settings.interactions_path,
        max_events_per_user=settings.max_events_per_user,
        max_users=settings.max_tracked_users,
    )
    engine = RecommendationEngine(repository=repository, cache=cache)
    app.state.recommendation_engine = engine
    app.state.course_graph = CourseGraph(engine.courses)
    app.state.user_interaction_store = interaction_store

    app.include_router(recommendation_router, prefix=settings.api_prefix)
    app.include_router(preference_router, prefix=settings.api_prefix)
    app.include_router(course_router, prefix=settings.api_prefix)
    return app


app = create_app()
