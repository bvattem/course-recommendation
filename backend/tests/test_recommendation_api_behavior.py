from __future__ import annotations

from fastapi.testclient import TestClient


def build_profile(**overrides):
    payload = {
        "user_id": "student_api",
        "degree": "Computer Science",
        "goal": "I want practical machine learning and backend engineering skills.",
        "interests": ["machine learning", "data engineering"],
        "completed_courses": ["COMPSCI 1MD3"],
        "preferred_difficulty": "intermediate",
        "top_n": 5,
        "weights": {
            "similarity": 0.6,
            "prerequisite": 0.25,
            "difficulty": 0.15,
            "popularity": 0.12,
            "recency": 0.08,
            "history": 1.0,
        },
        "user_history": [],
    }
    payload.update(overrides)
    return payload


def recommendation_by_code(response_json: dict, code: str) -> dict | None:
    return next(
        (item for item in response_json["recommendations"] if item["course"]["code"] == code),
        None,
    )


def test_recommendation_rank_improves_after_like(api_client: TestClient) -> None:
    profile = build_profile(user_id="rank_like_user")

    baseline = api_client.post("/recommend", json=profile)
    assert baseline.status_code == 200
    baseline_data = baseline.json()
    assert baseline_data["returned_count"] >= 3

    liked_target = baseline_data["recommendations"][1]
    liked_code = liked_target["course"]["code"]
    baseline_rank = liked_target["rank"]
    baseline_history_boost = liked_target["score_breakdown"]["history_boost"]

    like_response = api_client.post(
        "/preferences/like",
        json={"user_id": profile["user_id"], "course_code": liked_code},
    )
    assert like_response.status_code == 200

    reranked = api_client.post("/recommend", json=profile)
    assert reranked.status_code == 200
    reranked_data = reranked.json()

    liked_after = recommendation_by_code(reranked_data, liked_code)
    assert liked_after is not None
    assert liked_after["rank"] < baseline_rank
    assert liked_after["score_breakdown"]["history_boost"] > baseline_history_boost
    assert "Similar to a course you previously liked." in liked_after["explanations"]


def test_dismissed_course_is_removed_from_recommendations(api_client: TestClient) -> None:
    profile = build_profile(user_id="dismiss_user")

    baseline = api_client.post("/recommend", json=profile)
    assert baseline.status_code == 200
    baseline_data = baseline.json()
    assert baseline_data["recommendations"]

    dismissed_code = baseline_data["recommendations"][0]["course"]["code"]
    dismiss_response = api_client.post(
        "/preferences/dismiss",
        json={"user_id": profile["user_id"], "course_code": dismissed_code},
    )
    assert dismiss_response.status_code == 200

    reranked = api_client.post("/recommend", json=profile)
    assert reranked.status_code == 200
    reranked_data = reranked.json()
    reranked_codes = [item["course"]["code"] for item in reranked_data["recommendations"]]

    assert dismissed_code not in reranked_codes
    assert reranked_data["returned_count"] <= profile["top_n"]
    assert reranked_codes != [item["course"]["code"] for item in baseline_data["recommendations"]]


def test_recommendation_endpoint_enforces_top_n(api_client: TestClient) -> None:
    response = api_client.post("/recommend", json=build_profile(user_id="topn_user", top_n=2))
    assert response.status_code == 200
    data = response.json()

    assert data["returned_count"] == 2
    assert len(data["recommendations"]) == 2


def test_explanations_are_present_for_sparse_inputs(api_client: TestClient) -> None:
    response = api_client.post(
        "/recommend",
        json=build_profile(
            user_id="sparse_user",
            degree="",
            goal="",
            interests=[],
            completed_courses=[],
            top_n=3,
        ),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["recommendations"]

    for item in data["recommendations"]:
        explanations = item["explanations"]
        assert 1 <= len(explanations) <= 3
        assert all(isinstance(entry, str) and entry.strip() for entry in explanations)


def test_search_returns_sorted_relevant_results_and_normalized_query(api_client: TestClient) -> None:
    response = api_client.post("/search", json={"query": "   machine learning   ", "top_n": 2})
    assert response.status_code == 200
    data = response.json()

    assert data["query"] == "machine learning"
    assert data["returned_count"] == 2
    assert data["results"][0]["course_id"] == "COMPSCI 2ML3"
    assert data["results"][0]["similarity"] >= data["results"][1]["similarity"]


def test_search_rejects_whitespace_only_query(api_client: TestClient) -> None:
    response = api_client.post("/search", json={"query": "      ", "top_n": 5})
    assert response.status_code == 422
    assert response.json()["detail"] == "Query must contain non-whitespace text."


def test_repeated_like_is_idempotent_and_latest_interaction_wins(api_client: TestClient) -> None:
    user_id = "repeat_user"
    course_code = "COMPSCI 2AI4"

    first_like = api_client.post(
        "/preferences/like",
        json={"user_id": user_id, "course_code": course_code},
    )
    assert first_like.status_code == 200
    assert first_like.json()["total_events"] == 1

    second_like = api_client.post(
        "/preferences/like",
        json={"user_id": user_id, "course_code": course_code},
    )
    assert second_like.status_code == 200
    assert second_like.json()["total_events"] == 1
    assert second_like.json()["liked_courses"] == [course_code]

    dismiss = api_client.post(
        "/preferences/dismiss",
        json={"user_id": user_id, "course_code": course_code},
    )
    assert dismiss.status_code == 200
    dismiss_data = dismiss.json()
    assert dismiss_data["total_events"] == 2
    assert dismiss_data["liked_courses"] == []
    assert dismiss_data["dismissed_courses"] == [course_code]

    recommendation_response = api_client.post("/recommend", json=build_profile(user_id=user_id))
    assert recommendation_response.status_code == 200
    codes = [item["course"]["code"] for item in recommendation_response.json()["recommendations"]]
    assert course_code not in codes


def test_recommend_similar_rejects_whitespace_course_id(api_client: TestClient) -> None:
    response = api_client.post("/recommend-similar", json={"course_id": "   ", "top_n": 5})
    assert response.status_code == 422
    assert response.json()["detail"] == "course_id must contain non-whitespace text."


def test_like_rejects_course_not_in_catalog(api_client: TestClient) -> None:
    response = api_client.post(
        "/preferences/like",
        json={"user_id": "student_api", "course_code": "FAKE 9ZZ9"},
    )
    assert response.status_code == 404

    history = api_client.get("/preferences/history", params={"user_id": "student_api"})
    assert history.status_code == 200
    assert history.json()["total_events"] == 0


def test_user_id_with_unsafe_characters_is_rejected(api_client: TestClient) -> None:
    like = api_client.post(
        "/preferences/like",
        json={"user_id": "../../etc/passwd", "course_code": "COMPSCI 2AI4"},
    )
    assert like.status_code == 422

    history = api_client.get("/preferences/history", params={"user_id": "<script>"})
    assert history.status_code == 422

    recommend = api_client.post("/recommend", json=build_profile(user_id="bad user id!"))
    assert recommend.status_code == 422


def test_unrelated_course_without_prerequisites_does_not_outrank_relevant_courses(
    api_client: TestClient,
) -> None:
    response = api_client.post("/recommend", json=build_profile(user_id="relevance_check"))
    assert response.status_code == 200
    codes = [item["course"]["code"] for item in response.json()["recommendations"]]

    # HISTORY 1A03 has no prerequisites, which used to give it a free prerequisite score
    # high enough to beat relevant CS courses. It must never rank first for a CS/ML profile.
    assert codes, "expected recommendations"
    assert codes[0] != "HISTORY 1A03"
    if "HISTORY 1A03" in codes:
        assert codes.index("HISTORY 1A03") > codes.index("COMPSCI 2ML3")
