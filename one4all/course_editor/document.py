"""The open course: current selection, undo history, and saving."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from elearn.model import Block, Course, Lesson, SimStep, course_dir_from, load_course, save_course
from one4all.course_editor.ops import new_id, new_lesson
from one4all.qt import QObject, Signal

HISTORY_LIMIT = 300
MERGE_SECONDS = 1.0


@dataclass(frozen=True)
class Selection:
    """Ids of what the author is working on. Ids survive undo; objects do not."""

    lesson: str = ""
    block: str = ""
    step: str = ""
    steps: tuple[str, ...] = ()


@dataclass
class _Edit:
    """One history entry: the course after the edit, and where the edit happened."""

    label: str
    state: str
    before: Selection
    after: Selection
    merge: str = ""
    at: float = 0.0


class CourseDocument(QObject):
    """A course folder being edited.

    Every edit goes through ``edit``, which stores a snapshot. That keeps undo
    complete by construction: no edit needs its own inverse.
    """

    changed = Signal()

    def __init__(self, folder: Path, course: Course, parent: QObject | None = None):
        super().__init__(parent)
        self.folder = Path(folder)
        self.course = course
        self.selection = Selection(lesson=course.lessons[0].id)
        self._saved = _dump(course)
        self._history = [_Edit("", self._saved, self.selection, self.selection)]
        self._index = 0

    @classmethod
    def open(cls, folder: str | Path, parent: QObject | None = None) -> "CourseDocument":
        path = Path(folder)
        return cls(course_dir_from(path), load_course(path), parent)

    @classmethod
    def create(cls, folder: str | Path, title: str, parent: QObject | None = None) -> "CourseDocument":
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        course = Course(id=new_id("course"), title=title, lessons=[new_lesson("Lesson 1")])
        save_course(course, folder / "course.json")
        return cls(Path(folder), course, parent)

    # ------------------------------------------------------------ selection
    @property
    def lesson(self) -> Lesson:
        lessons = self.course.lessons
        return next((item for item in lessons if item.id == self.selection.lesson), lessons[0])

    @property
    def block(self) -> Block | None:
        return self.find_block(self.selection.block)

    @property
    def step(self) -> SimStep | None:
        block = self.block
        if block is None:
            return None
        return next((item for item in block.steps if item.id == self.selection.step), None)

    @property
    def selected_steps(self) -> list[SimStep]:
        """Selected steps in course order, always including the current one."""
        if self.step is None:
            return []
        wanted = {self.selection.step, *self.selection.steps}
        return [step for step in self.block.steps if step.id in wanted]

    def find_block(self, block_id: str) -> Block | None:
        return next((item for item in self.lesson.blocks if item.id == block_id), None)

    def select(self, selection: Selection) -> None:
        if selection != self.selection:
            self.selection = selection
            self.changed.emit()

    def select_step(self, step_id: str, block_id: str = "") -> None:
        self.select(Selection(self.lesson.id, block_id or self.selection.block, step_id))

    # ------------------------------------------------------------ history
    def edit(
        self,
        label: str,
        change: Callable[[], object],
        *,
        select: Selection | None = None,
        merge: str = "",
    ) -> bool:
        """Run *change* on the course and record it as one undoable edit.

        Quick successive edits that share a *merge* key, such as typing, become a
        single undo step. If *change* raises, the course is restored.
        """
        top = self._history[self._index]
        try:
            change()
        except Exception:
            self.course = _load(top.state)
            raise
        state = _dump(self.course)
        if state == top.state:
            return False
        before = self.selection
        self.selection = select or before
        del self._history[self._index + 1:]
        now = time.monotonic()
        if merge and merge == top.merge and now - top.at < MERGE_SECONDS and top.state != self._saved:
            top.state, top.after, top.at = state, self.selection, now
        else:
            self._history.append(_Edit(label, state, before, self.selection, merge, now))
            del self._history[:-HISTORY_LIMIT]
            self._index = len(self._history) - 1
        self.changed.emit()
        return True

    @property
    def undo_label(self) -> str:
        return self._history[self._index].label if self._index else ""

    @property
    def redo_label(self) -> str:
        following = self._history[self._index + 1:]
        return following[0].label if following else ""

    def undo(self) -> None:
        if self._index:
            undone = self._history[self._index]
            self._index -= 1
            self._restore(undone.before)

    def redo(self) -> None:
        if self._index + 1 < len(self._history):
            self._index += 1
            self._restore(self._history[self._index].after)

    def _restore(self, selection: Selection) -> None:
        entry = self._history[self._index]
        self._history[self._index] = replace(entry, merge="")
        self.course = _load(entry.state)
        self.selection = selection
        self.changed.emit()

    # ------------------------------------------------------------ files
    @property
    def media_dir(self) -> Path:
        return self.folder / "media"

    @property
    def dirty(self) -> bool:
        return self._history[self._index].state != self._saved

    def save(self) -> Path:
        """Write course.json, replacing the old file only once the new one is complete."""
        target = self.folder / "course.json"
        partial = self.folder / "course.json.partial"
        save_course(self.course, partial)
        os.replace(partial, target)
        self._saved = self._history[self._index].state
        self.changed.emit()
        return target


def _dump(course: Course) -> str:
    return json.dumps(course.to_dict())


def _load(state: str) -> Course:
    return Course.from_dict(json.loads(state))
