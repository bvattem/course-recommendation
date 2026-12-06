from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.models.schemas import (
    CourseOut,
    RecommendationItem,
    ScoreBreakdown,
    SearchResultItem,
    UserHistoryEvent,
    UserProfile,
)
from app.services.cache import TTLCache
from app.services.course_repository import CourseRecord, CourseRepository

# Stage 1 candidate retrieval: only courses that actually match the profile (plus courses
# similar to ones the user liked) move on to scoring, so a course is never recommended just
# because it has no prerequisites.
CANDIDATE_POOL_SIZE = 200
LIKED_CANDIDATE_POOL_SIZE = 50
# A candidate must match at least this fraction of the best match's similarity.
MIN_RELATIVE_SIMILARITY = 0.4
# Share of the semantic score that comes from how well the profile matches the course's whole
# department (its average TF-IDF vector), not just the one course description. This stops a
# single shared word ("systems") from pulling in courses from unrelated programs.
DEPARTMENT_MATCH_SHARE = 0.25

EVENT_WEIGHTS = {
    "view": 0.15,
    "like": 0.7,
    "save": 0.9,
    "enroll": 1.15,
    "complete": 1.35,
    "dismiss": -1.1,
}

DIFFICULTY_TO_NUMERIC = {
    "beginner": 1,
    "intermediate": 2,
    "advanced": 3,
}


@dataclass(slots=True)
class IntermediateScore:
    course: CourseRecord
    base_rank: int
    similarity: float
    prerequisite_score: float
    difficulty_score: float
    missing_prerequisites: list[str]
    reasons: list[str]
    base_score: float
    # Blended 0-1 relevance (course match + department match) used for explanations.
    semantic_score: float = 0.0


class RecommendationEngine:
    """Two-stage recommender with TF-IDF semantic search and score reranking."""

    def __init__(self, repository: CourseRepository, cache: TTLCache[list[RecommendationItem]]) -> None:
        self._cache = cache
        self._courses = repository.load()
        self._course_map = {course.code: course for course in self._courses}
        self._course_index_by_code = {course.code: index for index, course in enumerate(self._courses)}

        self._vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            min_df=1,
            max_features=5000,
            sublinear_tf=True,
        )
        corpus = [course.search_text for course in self._courses]
        self._course_vectors = self._vectorizer.fit_transform(corpus)
        self._departments = sorted({course.department for course in self._courses})
        department_index = {department: index for index, department in enumerate(self._departments)}
        self._course_department_index = np.array(
            [department_index[course.department] for course in self._courses], dtype=int
        )
        self._department_vectors = np.vstack(
            [
                np.asarray(self._course_vectors[self._course_department_index == index].mean(axis=0))
                for index in range(len(self._departments))
            ]
        ) if self._departments else np.zeros((0, self._course_vectors.shape[1]))
        self._dataset_fingerprint = self._build_dataset_fingerprint()

    @property
    def courses(self) -> list[CourseRecord]:
        return list(self._courses)

    def has_course(self, course_code: str) -> bool:
        return course_code in self._course_map

    @property
    def total_courses(self) -> int:
        return len(self._courses)

    def recommend(self, profile: UserProfile) -> tuple[list[RecommendationItem], bool]:
        cache_key = self._make_cache_key(profile)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached, True

        completed_set = {self._normalize_code(code) for code in profile.completed_courses if code}
        user_vector = self._vectorize_profile(profile)
        semantic_similarities = cosine_similarity(user_vector, self._course_vectors).ravel()
        department_similarities = (
            cosine_similarity(user_vector, self._department_vectors).ravel()
            if len(self._departments)
            else np.zeros(0)
        )

        # Stage 1: retrieve relevant candidates, then rank them on semantic fit + prereq + difficulty.
        candidate_indices = self._select_candidates(profile, semantic_similarities)
        base_ranked = self._primary_rank(
            profile, semantic_similarities, department_similarities, completed_set, candidate_indices
        )
        # Stage 2: business-style reranking for popularity, freshness, and user behavior.
        reranked = self._rerank(profile, base_ranked)

        top_n = reranked[: profile.top_n]
        items: list[RecommendationItem] = []
        for index, row in enumerate(top_n, start=1):
            score_breakdown = ScoreBreakdown(
                similarity=round(row.similarity, 6),
                prerequisite_score=round(row.prerequisite_score, 6),
                difficulty_score=round(row.difficulty_score, 6),
                base_score=round(row.base_score, 6),
                popularity_boost=round(row.popularity_boost, 6),
                recency_boost=round(row.recency_boost, 6),
                history_boost=round(row.history_boost, 6),
                final_score=round(row.final_score, 6),
            )

            course = row.course
            course_out = CourseOut(
                code=course.code,
                title=course.title,
                description=course.description,
                units=course.units,
                level=course.level,
                difficulty=course.difficulty,
                department=course.department,
                popularity_score=round(course.popularity_score, 4),
                recency_score=round(course.recency_score, 4),
            )

            items.append(
                RecommendationItem(
                    rank=index,
                    base_rank=row.base_rank,
                    rerank_delta=row.base_rank - index,
                    course=course_out,
                    reasons=row.reasons,
                    explanations=row.explanations,
                    missing_prerequisites=row.missing_prerequisites,
                    score_breakdown=score_breakdown,
                )
            )

        self._cache.set(cache_key, items)
        return items, False

    def search(self, query: str, top_n: int = 10) -> list[SearchResultItem]:
        normalized_query = " ".join(str(query or "").split()).strip().lower()
        if not normalized_query:
            return []

        query_vector = self._vectorizer.transform([normalized_query])
        similarities = cosine_similarity(query_vector, self._course_vectors).ravel()

        ranked_indices = np.argsort(similarities)[::-1]
        results: list[SearchResultItem] = []

        for index in ranked_indices:
            similarity = float(similarities[index])
            if similarity <= 0:
                continue

            course = self._courses[index]
            results.append(
                SearchResultItem(
                    course_id=course.code,
                    title=course.title,
                    description=course.description,
                    similarity=round(similarity, 6),
                )
            )

            if len(results) >= top_n:
                break

        return results

    def recommend_similar(self, course_id: str, top_n: int = 10) -> list[SearchResultItem]:
        normalized_course_id = self._normalize_code(course_id)
        if not normalized_course_id:
            return []

        seed_index = self._course_index_by_code.get(normalized_course_id)
        if seed_index is None:
            raise ValueError(f"Course '{normalized_course_id}' was not found.")

        similarities = cosine_similarity(self._course_vectors[seed_index], self._course_vectors).ravel()
        ranked_indices = np.argsort(similarities)[::-1]
        results: list[SearchResultItem] = []

        for index in ranked_indices:
            if index == seed_index:
                continue

            similarity = float(similarities[index])
            if similarity <= 0:
                continue

            course = self._courses[index]
            results.append(
                SearchResultItem(
                    course_id=course.code,
                    title=course.title,
                    description=course.description,
                    similarity=round(similarity, 6),
                )
            )

            if len(results) >= top_n:
                break

        return results

    def _vectorize_profile(self, profile: UserProfile):
        profile_text = " ".join(
            token.strip().lower()
            for token in [
                profile.degree,
                profile.goal,
                " ".join(profile.interests),
            ]
            if token
        )
        return self._vectorizer.transform([profile_text])

    def _select_candidates(self, profile: UserProfile, semantic_similarities: np.ndarray) -> list[int]:
        order = np.argsort(-semantic_similarities, kind="stable")
        best_match = float(semantic_similarities[order[0]]) if order.size else 0.0
        threshold = max(best_match * MIN_RELATIVE_SIMILARITY, 1e-9)
        candidates = [
            int(index)
            for index in order[:CANDIDATE_POOL_SIZE]
            if semantic_similarities[index] >= threshold
        ]

        liked_courses, _ = self._derive_feedback_sets(profile.user_history)
        if liked_courses:
            liked_similarity = self._build_similarity_map(liked_courses)
            closest_to_liked = sorted(liked_similarity.items(), key=lambda item: item[1], reverse=True)
            candidates.extend(
                self._course_index_by_code[code]
                for code, score in closest_to_liked[:LIKED_CANDIDATE_POOL_SIZE]
                if score > 0
            )

        # Sparse profiles may match very few courses; top up so we can still fill top_n.
        minimum_pool = profile.top_n + len(profile.completed_courses) + 10
        if len(set(candidates)) < minimum_pool:
            if best_match > 0:
                fallback_order = order
            else:
                # Nothing in the profile matched any course text: fall back to popular courses.
                fallback_order = np.argsort(
                    -np.array([course.popularity_score for course in self._courses]), kind="stable"
                )
            candidates.extend(int(index) for index in fallback_order[: minimum_pool * 2])

        return list(dict.fromkeys(candidates))

    def _primary_rank(
        self,
        profile: UserProfile,
        semantic_similarities: np.ndarray,
        department_similarities: np.ndarray,
        completed_set: set[str],
        candidate_indices: list[int],
    ) -> list[IntermediateScore]:
        weights = profile.weights
        target_difficulty = DIFFICULTY_TO_NUMERIC[profile.preferred_difficulty]
        # Raw TF-IDF cosine scores are small (often < 0.3). Scale by the best match so semantic
        # fit uses the full 0-1 range and is not drowned out by prerequisite/difficulty scores.
        max_similarity = float(semantic_similarities.max()) if semantic_similarities.size else 0.0
        similarity_scale = max_similarity if max_similarity > 0 else 1.0
        max_department_similarity = (
            float(department_similarities.max()) if department_similarities.size else 0.0
        )
        department_scale = max_department_similarity if max_department_similarity > 0 else 1.0

        scored: list[IntermediateScore] = []
        for index in candidate_indices:
            course = self._courses[index]
            if course.code in completed_set:
                continue

            prerequisite_score, missing_prerequisites, prerequisite_reason = self._score_prerequisites(
                course=course,
                completed_set=completed_set,
            )
            difficulty_score = self._score_difficulty(course.difficulty, target_difficulty)
            similarity = float(semantic_similarities[index])
            relative_similarity = similarity / similarity_scale
            department_match = (
                float(department_similarities[self._course_department_index[index]]) / department_scale
                if department_similarities.size
                else 0.0
            )
            semantic_score = (
                (1.0 - DEPARTMENT_MATCH_SHARE) * relative_similarity
                + DEPARTMENT_MATCH_SHARE * department_match
            )

            base_score = (
                semantic_score * weights.similarity
                + prerequisite_score * weights.prerequisite
                + difficulty_score * weights.difficulty
            )

            reasons = [
                f"Semantic similarity {similarity:.3f} ({relative_similarity:.0%} of best match)",
                f"Department match {department_match:.0%} ({course.department})",
                prerequisite_reason,
                f"Difficulty alignment {difficulty_score:.3f}",
            ]

            if course.missing_fields_filled:
                reasons.append(
                    "Auto-filled missing details: " + ", ".join(course.missing_fields_filled)
                )

            scored.append(
                IntermediateScore(
                    course=course,
                    base_rank=0,
                    similarity=similarity,
                    prerequisite_score=prerequisite_score,
                    difficulty_score=difficulty_score,
                    missing_prerequisites=missing_prerequisites,
                    reasons=reasons,
                    base_score=base_score,
                    semantic_score=semantic_score,
                )
            )

        scored.sort(key=lambda item: item.base_score, reverse=True)
        for index, item in enumerate(scored, start=1):
            item.base_rank = index
        return scored

    def _rerank(self, profile: UserProfile, base_ranked: list[IntermediateScore]):
        history_affinity_by_course, history_affinity_by_department = self._build_history_affinity(
            profile.user_history
        )
        liked_courses, dismissed_courses = self._derive_feedback_sets(profile.user_history)
        liked_similarity_map = self._build_similarity_map(liked_courses)
        dismissed_similarity_map = self._build_similarity_map(dismissed_courses)

        @dataclass(slots=True)
        class FinalRow:
            course: CourseRecord
            similarity: float
            prerequisite_score: float
            difficulty_score: float
            missing_prerequisites: list[str]
            reasons: list[str]
            explanations: list[str]
            base_rank: int
            base_score: float
            popularity_boost: float
            recency_boost: float
            history_boost: float
            final_score: float

        final_rows: list[FinalRow] = []
        for row in base_ranked:
            weights = profile.weights
            if row.course.code in dismissed_courses:
                # Explicit dismiss signals are treated as hard filters for this single-user setup.
                continue

            popularity_boost = row.course.popularity_score * weights.popularity
            recency_boost = row.course.recency_score * weights.recency

            raw_history_signal = (
                history_affinity_by_course.get(row.course.code, 0.0)
                + history_affinity_by_department.get(row.course.department, 0.0) * 0.6
            )
            normalized_history_signal = max(-1.0, min(1.0, raw_history_signal / 2.0))
            history_boost = normalized_history_signal * weights.history

            # Keep feedback explainable: boost courses semantically close to liked courses,
            # and down-rank courses similar to dismissed ones.
            liked_similarity = liked_similarity_map.get(row.course.code, 0.0)
            dismissed_similarity = dismissed_similarity_map.get(row.course.code, 0.0)
            similarity_feedback = (liked_similarity * 0.14) - (dismissed_similarity * 0.20)
            explanations = self._build_explanations(
                semantic_score=row.semantic_score,
                liked_similarity=liked_similarity,
                difficulty_score=row.difficulty_score,
                has_liked_courses=bool(liked_courses),
                meets_listed_prerequisites=bool(row.course.prerequisites) and row.prerequisite_score >= 1.0,
            )

            if row.course.code in liked_courses:
                similarity_feedback += 0.10
            history_boost += similarity_feedback
            history_boost = max(-0.30, min(0.30, history_boost))

            final_score = row.base_score + popularity_boost + recency_boost + history_boost
            reasons = list(row.reasons)
            reasons.extend(
                [
                    f"Popularity rerank +{popularity_boost:.3f}",
                    f"Recency rerank +{recency_boost:.3f}",
                    f"History rerank {history_boost:+.3f} (liked_sim {liked_similarity:.2f}, dismissed_sim {dismissed_similarity:.2f})",
                ]
            )

            final_rows.append(
                FinalRow(
                    course=row.course,
                    similarity=row.similarity,
                    prerequisite_score=row.prerequisite_score,
                    difficulty_score=row.difficulty_score,
                    missing_prerequisites=row.missing_prerequisites,
                    reasons=reasons,
                    explanations=explanations,
                    base_rank=row.base_rank,
                    base_score=row.base_score,
                    popularity_boost=popularity_boost,
                    recency_boost=recency_boost,
                    history_boost=history_boost,
                    final_score=final_score,
                )
            )

        final_rows.sort(
            key=lambda item: (item.final_score, item.base_score, item.course.code),
            reverse=True,
        )
        return final_rows

    def _score_prerequisites(self, course: CourseRecord, completed_set: set[str]) -> tuple[float, list[str], str]:
        groups = course.prerequisite_groups or [[code] for code in course.prerequisites]
        if not groups:
            return 1.0, [], "Prerequisites satisfied (none required)"

        unmet_groups = [group for group in groups if not any(code in completed_set for code in group)]
        coverage = (len(groups) - len(unmet_groups)) / len(groups)
        # Report one representative code per unmet requirement (the first listed alternative).
        missing = list(dict.fromkeys(group[0] for group in unmet_groups))

        conflicts = [code for code in course.antirequisites if code in completed_set]
        antireq_penalty = 0.25 if conflicts else 0.0

        score = max(0.0, coverage - antireq_penalty)
        reason = (
            "Prerequisites fully matched"
            if not unmet_groups
            else f"Meets {len(groups) - len(unmet_groups)} of {len(groups)} prerequisite requirements"
        )
        if antireq_penalty > 0:
            reason = reason + "; antirequisite conflict detected"

        return score, missing, reason

    @staticmethod
    def _build_explanations(
        *,
        semantic_score: float,
        liked_similarity: float,
        difficulty_score: float,
        has_liked_courses: bool,
        meets_listed_prerequisites: bool = False,
    ) -> list[str]:
        explanations: list[str] = []

        if semantic_score >= 0.5:
            explanations.append("Matches your interests and learning goal.")

        if has_liked_courses and liked_similarity >= 0.32:
            explanations.append("Similar to a course you previously liked.")

        if meets_listed_prerequisites:
            explanations.append("You meet its prerequisites.")

        if difficulty_score >= 0.75:
            explanations.append("Aligns with your preferred difficulty level.")

        if not explanations:
            candidates = [
                ("Matches your interests and learning goal.", semantic_score),
                ("Aligns with your preferred difficulty level.", difficulty_score),
            ]

            if has_liked_courses:
                candidates.append(("Similar to a course you previously liked.", liked_similarity))

            candidates.sort(key=lambda item: item[1], reverse=True)
            explanations.append(candidates[0][0])

        return explanations[:3]

    @staticmethod
    def _score_difficulty(course_difficulty: str, target_difficulty: int) -> float:
        numeric = DIFFICULTY_TO_NUMERIC.get(course_difficulty, 2)
        return max(0.0, 1.0 - (abs(target_difficulty - numeric) / 2.0))

    def _build_history_affinity(
        self,
        events: list[UserHistoryEvent],
    ) -> tuple[dict[str, float], dict[str, float]]:
        course_scores: dict[str, float] = {}
        department_scores: dict[str, float] = {}

        for event in events:
            normalized_code = self._normalize_code(event.course_code)
            if not normalized_code:
                continue

            delta = EVENT_WEIGHTS.get(event.event_type, 0.0)
            course_scores[normalized_code] = course_scores.get(normalized_code, 0.0) + delta

            course = self._course_map.get(normalized_code)
            if course is None:
                continue

            department_scores[course.department] = department_scores.get(course.department, 0.0) + delta

        normalized_course_scores = {
            code: math.tanh(score / 2.0)
            for code, score in course_scores.items()
        }
        normalized_department_scores = {
            dept: math.tanh(score / 3.0)
            for dept, score in department_scores.items()
        }

        return normalized_course_scores, normalized_department_scores

    def _derive_feedback_sets(
        self,
        events: list[UserHistoryEvent],
    ) -> tuple[set[str], set[str]]:
        latest_event_by_course: dict[str, str] = {}

        for event in events:
            normalized_code = self._normalize_code(event.course_code)
            if not normalized_code:
                continue
            latest_event_by_course[normalized_code] = event.event_type

        liked = {code for code, event_type in latest_event_by_course.items() if event_type == "like"}
        dismissed = {code for code, event_type in latest_event_by_course.items() if event_type == "dismiss"}
        return liked, dismissed

    def _build_similarity_map(self, seed_course_codes: set[str]) -> dict[str, float]:
        if not seed_course_codes:
            return {}

        seed_indices = [
            self._course_index_by_code[code]
            for code in seed_course_codes
            if code in self._course_index_by_code
        ]
        if not seed_indices:
            return {}

        similarity_matrix = cosine_similarity(self._course_vectors, self._course_vectors[seed_indices])
        max_similarity = np.asarray(similarity_matrix.max(axis=1)).ravel()
        return {
            self._courses[index].code: float(max_similarity[index])
            for index in range(len(self._courses))
        }

    def _make_cache_key(self, profile: UserProfile) -> str:
        payload = {
            "profile": profile.model_dump(mode="json"),
            "dataset": self._dataset_fingerprint,
        }
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def _build_dataset_fingerprint(self) -> str:
        payload = [
            {
                "code": course.code,
                "title": course.title,
                "units": course.units,
                "level": course.level,
            }
            for course in self._courses
        ]
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.md5(serialized.encode("utf-8")).hexdigest()  # noqa: S324

    @staticmethod
    def _normalize_code(code: str) -> str:
        return str(code or "").upper().replace("\u00a0", " ").strip()
