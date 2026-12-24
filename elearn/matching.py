"""Answer matching for type-in simulation steps and quiz scoring helpers."""

from __future__ import annotations


def normalize_answer(value: str) -> str:
    """Case-insensitive, whitespace-trimmed form used for type-step matching."""
    return " ".join(str(value).strip().lower().split())


def answer_matches(given: str, accepted: list[str]) -> bool:
    """Return True if *given* matches any accepted answer after normalization."""
    needle = normalize_answer(given)
    if not needle:
        return False
    return any(normalize_answer(item) == needle for item in accepted)


def score_quiz(questions: list[dict], responses: dict[str, list[str]]) -> tuple[int, int, float]:
    """Return (correct_count, total, percent) for a quiz.

    *responses* maps question id to the list of selected option ids.
    A question is correct when the selected set equals the correct set.
    """
    total = len(questions)
    if total == 0:
        return 0, 0, 100.0
    correct = 0
    for question in questions:
        qid = question["id"]
        expected = {opt["id"] for opt in question["options"] if opt.get("correct")}
        given = set(responses.get(qid) or [])
        if given == expected and expected:
            correct += 1
    percent = round(100.0 * correct / total, 2)
    return correct, total, percent
