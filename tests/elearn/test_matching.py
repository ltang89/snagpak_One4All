import elearn_support  # noqa: F401
from elearn.matching import answer_matches, normalize_answer, score_quiz


def test_normalize_trims_and_folds_case():
    assert normalize_answer("  Jordan   Hale ") == "jordan hale"


def test_type_answers_are_case_insensitive_and_trimmed():
    accepted = ["Jordan Hale", "J. Hale"]
    assert answer_matches("jordan hale", accepted)
    assert answer_matches("  J. HALE  ", accepted)
    assert not answer_matches("Jordan", accepted)
    assert not answer_matches("", accepted)


def test_quiz_score_requires_exact_option_set():
    questions = [
        {
            "id": "q1",
            "options": [
                {"id": "a", "correct": True},
                {"id": "b", "correct": False},
            ],
        },
        {
            "id": "q2",
            "options": [
                {"id": "c", "correct": True},
                {"id": "d", "correct": True},
                {"id": "e", "correct": False},
            ],
        },
    ]
    correct, total, percent = score_quiz(questions, {"q1": ["a"], "q2": ["c", "d"]})
    assert (correct, total, percent) == (2, 2, 100.0)
    correct, total, percent = score_quiz(questions, {"q1": ["a"], "q2": ["c"]})
    assert correct == 1
    assert percent == 50.0
