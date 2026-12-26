"""Record-once click recorder that turns a real task into an elearn simulation."""

from one4all.recorder.engine import RecorderEngine, RecorderResult, replace_screenshot, splice_recorded_range
from one4all.recorder.platform import RecordingSupport, recording_support
from one4all.recorder.session import RecordingSession, SessionConfig

__all__ = [
    "RecorderEngine",
    "RecorderResult",
    "RecordingSession",
    "RecordingSupport",
    "SessionConfig",
    "recording_support",
    "replace_screenshot",
    "splice_recorded_range",
]
