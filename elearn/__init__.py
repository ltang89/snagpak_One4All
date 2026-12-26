"""Qt-free e-learning core: course model, HTML5 player, and LMS exporters."""

from elearn.model import (
    Course,
    load_course,
    save_course,
    validate_course,
    replace_step_screenshot,
    replace_step_range,
    splice_steps,
    effective_masks,
)
from elearn.export import export_web, export_scorm12, export_scorm2004, export_cmi5
from elearn.library import adopt_screenshot_paths, replace_asset
from elearn.objectives import objective_warnings
from elearn.similar import accept_match, reject_match, suggest_matches, unlink_step

__all__ = [
    "Course",
    "load_course",
    "save_course",
    "validate_course",
    "replace_step_screenshot",
    "replace_step_range",
    "splice_steps",
    "effective_masks",
    "export_web",
    "export_scorm12",
    "export_scorm2004",
    "export_cmi5",
]

__version__ = "0.1.0"
