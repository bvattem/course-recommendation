from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.models.schemas import CourseGraphCourse, CourseGraphNode, CourseGraphResponse
from app.services.course_graph import CourseGraph

router = APIRouter(tags=["courses"])


@router.get("/course-graph", response_model=CourseGraphResponse)
def get_course_graph(
    request: Request,
    course_code: str = Query(min_length=3, max_length=24, description="Course code, e.g. COMPSCI 2C03"),
    unlock_limit: int = Query(default=12, ge=1, le=50),
) -> CourseGraphResponse:
    graph: CourseGraph = request.app.state.course_graph
    result = graph.get(course_code, unlock_limit=unlock_limit)
    if result is None:
        normalized = " ".join(course_code.upper().split())
        raise HTTPException(status_code=404, detail=f"Unknown course_code: {normalized}")

    return CourseGraphResponse(
        course=CourseGraphCourse(
            code=result.course.code,
            title=result.course.title,
            prerequisite_text=result.course.prerequisite_text,
        ),
        prerequisites=[CourseGraphNode(code=node.code, title=node.title) for node in result.prerequisites],
        unlocks=[CourseGraphNode(code=node.code, title=node.title) for node in result.unlocks],
        total_unlocks=result.total_unlocks,
    )
