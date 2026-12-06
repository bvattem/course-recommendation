from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, computed_field


DifficultyLabel = Literal["beginner", "intermediate", "advanced"]
HistoryEventType = Literal["view", "like", "save", "dismiss", "enroll", "complete"]
PreferenceEventType = Literal["like", "dismiss"]

# user_id is client-supplied (no auth in this demo), so keep it to a safe, bounded charset.
# An empty value falls back to the default demo user.
USER_ID_PATTERN = r"^[A-Za-z0-9_.-]{0,64}$"
USER_ID_DESCRIPTION = "Letters, digits, '_', '-' or '.', up to 64 characters."


class ScoreWeights(BaseModel):
    """Weights for both primary ranking and secondary reranking."""

    similarity: float = Field(default=0.6, ge=0.0, le=2.0)
    prerequisite: float = Field(default=0.25, ge=0.0, le=2.0)
    difficulty: float = Field(default=0.15, ge=0.0, le=2.0)
    popularity: float = Field(default=0.12, ge=0.0, le=1.0)
    recency: float = Field(default=0.08, ge=0.0, le=1.0)
    history: float = Field(default=0.14, ge=0.0, le=1.0)


class UserHistoryEvent(BaseModel):
    course_code: str = Field(min_length=3, max_length=24)
    event_type: HistoryEventType


class UserProfile(BaseModel):
    user_id: str | None = Field(default=None, max_length=64, pattern=USER_ID_PATTERN, description=USER_ID_DESCRIPTION)
    degree: str = Field(default="", max_length=200)
    goal: str = Field(default="", max_length=500)
    interests: list[str] = Field(default_factory=list, max_length=25)
    completed_courses: list[str] = Field(default_factory=list, max_length=200)
    preferred_difficulty: DifficultyLabel = "intermediate"
    top_n: int = Field(default=10, ge=1, le=50)
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    user_history: list[UserHistoryEvent] = Field(default_factory=list, max_length=500)


class CourseOut(BaseModel):
    code: str
    title: str
    description: str
    units: float
    level: int
    difficulty: DifficultyLabel
    department: str
    popularity_score: float
    recency_score: float


class ScoreBreakdown(BaseModel):
    similarity: float
    prerequisite_score: float
    difficulty_score: float
    base_score: float
    popularity_boost: float
    recency_boost: float
    history_boost: float
    final_score: float


class RecommendationItem(BaseModel):
    rank: int
    base_rank: int
    rerank_delta: int
    course: CourseOut
    reasons: list[str]
    explanations: list[str]
    missing_prerequisites: list[str]
    score_breakdown: ScoreBreakdown

    @computed_field(return_type=str)
    @property
    def recommendation_summary(self) -> str:
        return f"{self.course.code} ranked #{self.rank} with score {self.score_breakdown.final_score:.3f}"


class RecommendationResponse(BaseModel):
    user_id: str | None = None
    total_candidates: int
    returned_count: int
    cache_hit: bool
    recommendations: list[RecommendationItem]


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_n: int = Field(default=10, ge=1, le=50)


class SimilarRequest(BaseModel):
    course_id: str = Field(min_length=3, max_length=24)
    top_n: int = Field(default=10, ge=1, le=50)


class SearchResultItem(BaseModel):
    course_id: str
    title: str
    description: str
    similarity: float


class SearchResponse(BaseModel):
    query: str
    total_candidates: int
    returned_count: int
    results: list[SearchResultItem]


class SimilarResponse(BaseModel):
    course_id: str
    total_candidates: int
    returned_count: int
    results: list[SearchResultItem]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    loaded_courses: int


class PreferenceActionRequest(BaseModel):
    user_id: str | None = Field(default=None, max_length=64, pattern=USER_ID_PATTERN, description=USER_ID_DESCRIPTION)
    course_code: str = Field(min_length=3, max_length=24)


class PreferenceHistoryEvent(BaseModel):
    course_code: str
    event_type: PreferenceEventType
    timestamp: datetime


class PreferenceHistoryResponse(BaseModel):
    user_id: str
    total_events: int
    liked_courses: list[str]
    dismissed_courses: list[str]
    events: list[PreferenceHistoryEvent]


class CourseGraphNode(BaseModel):
    code: str
    title: str


class CourseGraphCourse(CourseGraphNode):
    prerequisite_text: str


class CourseGraphResponse(BaseModel):
    course: CourseGraphCourse
    prerequisites: list[CourseGraphNode]
    unlocks: list[CourseGraphNode]
    total_unlocks: int
