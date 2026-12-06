from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.course_repository import _extract_course_codes

KNOWN_DEPARTMENTS = {"COMPSCI", "MATH", "SFWRENG"}


def test_extract_course_codes_inherits_department_for_bare_numbers() -> None:
    text = ":   COMPSCI 1DM3    or 2DM3;   COMPSCI 1XC3    or   1XD3    or   MATH 1MP3    , and registration"
    assert _extract_course_codes(text, KNOWN_DEPARTMENTS) == [
        "COMPSCI 1DM3",
        "COMPSCI 2DM3",
        "COMPSCI 1XC3",
        "COMPSCI 1XD3",
        "MATH 1MP3",
    ]


def test_extract_course_codes_ignores_plain_numbers_and_non_departments() -> None:
    text = "Normally, students complete 130 hours of work; Grade 12 Calculus or 4U MATH."
    assert _extract_course_codes(text, KNOWN_DEPARTMENTS) == []


def test_course_graph_returns_prerequisites_and_unlocks(api_client: TestClient) -> None:
    response = api_client.get("/course-graph", params={"course_code": "compsci 1md3"})
    assert response.status_code == 200
    data = response.json()

    assert data["course"]["code"] == "COMPSCI 1MD3"
    assert data["prerequisites"] == []
    unlock_codes = [node["code"] for node in data["unlocks"]]
    assert unlock_codes == ["COMPSCI 2AI4", "COMPSCI 2DB3", "COMPSCI 2ML3"]
    assert data["total_unlocks"] == 3


def test_course_graph_links_both_directions(api_client: TestClient) -> None:
    data = api_client.get("/course-graph", params={"course_code": "COMPSCI 2ML3"}).json()
    assert [node["code"] for node in data["prerequisites"]] == ["COMPSCI 1MD3"]
    assert [node["code"] for node in data["unlocks"]] == ["COMPSCI 3RL3"]
    assert data["course"]["prerequisite_text"] == "COMPSCI 1MD3"


def test_course_graph_limits_unlocks_but_reports_total(api_client: TestClient) -> None:
    data = api_client.get(
        "/course-graph", params={"course_code": "COMPSCI 1MD3", "unlock_limit": 1}
    ).json()
    assert len(data["unlocks"]) == 1
    assert data["total_unlocks"] == 3


def test_course_graph_unknown_course_returns_404(api_client: TestClient) -> None:
    response = api_client.get("/course-graph", params={"course_code": "FAKE 9ZZ9"})
    assert response.status_code == 404


def test_requirement_groups_treat_or_as_alternatives() -> None:
    from app.services.course_repository import _extract_requirement_groups

    text = ":   COMPSCI 2C03    or   SFWRENG 2C03    ,   COMPSCI 2AC3    or 2FA3 or   SFWRENG 2FA3"
    assert _extract_requirement_groups(text, KNOWN_DEPARTMENTS) == [
        ["COMPSCI 2C03", "SFWRENG 2C03"],
        ["COMPSCI 2AC3", "COMPSCI 2FA3", "SFWRENG 2FA3"],
    ]

    text = "One of COMPSCI 1MD3, COMPSCI 1XC3, MATH 1MP3; and MATH 1ZA3"
    assert _extract_requirement_groups(text, KNOWN_DEPARTMENTS) == [
        ["COMPSCI 1MD3", "COMPSCI 1XC3", "MATH 1MP3"],
        ["MATH 1ZA3"],
    ]
