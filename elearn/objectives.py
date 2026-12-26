"""Learning-objective warnings that do not block saving a course."""

from __future__ import annotations

from elearn.model import Course


def objective_warnings(course: Course) -> list[str]:
    declared: dict[str, str] = {}
    warnings: list[str] = []
    for lesson in course.lessons:
        for objective in lesson.objectives:
            declared[objective.id] = lesson.id
    assessed: set[str] = set()
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "quiz":
                for question in block.questions:
                    for objective_id in question.objectives:
                        if objective_id not in declared:
                            warnings.append(
                                f"question {question.id}: objective {objective_id!r} is not declared"
                            )
                        else:
                            assessed.add(objective_id)
            if block.type == "sim":
                for step in block.steps:
                    for objective_id in step.objectives:
                        if objective_id not in declared:
                            warnings.append(
                                f"step {step.id}: objective {objective_id!r} is not declared"
                            )
                        else:
                            assessed.add(objective_id)
    for objective_id, lesson_id in declared.items():
        if objective_id not in assessed:
            warnings.append(
                f"lesson {lesson_id}: objective {objective_id!r} has no quiz item or sim step"
            )
    return warnings
