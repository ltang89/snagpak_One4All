"""Learning objectives, tag pickers, and objective warnings."""

from __future__ import annotations

from elearn.model import Objective
from elearn.objectives import objective_warnings
from one4all.course_editor.ops import new_id
from one4all.qt import Qt, Signal
from one4all.qt import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def course_objectives(course) -> list[Objective]:
    found: list[Objective] = []
    for lesson in course.lessons:
        found.extend(lesson.objectives)
    return found


class ObjectiveTagPicker(QWidget):
    """Check the lesson objectives that a quiz item or Test Me step assesses."""

    changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ObjectiveTagPicker")
        self._loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        label = QLabel("Objectives")
        label.setObjectName("SectionLabel")
        self.list = QListWidget()
        self.list.setObjectName("ObjectiveTags")
        self.list.setMaximumHeight(72)
        self.list.itemChanged.connect(self._item_changed)
        layout.addWidget(label)
        layout.addWidget(self.list)

    def set_objectives(self, objectives: list[Objective], selected: list[str]) -> None:
        self._loading = True
        self.list.clear()
        chosen = set(selected)
        for objective in objectives:
            item = QListWidgetItem(objective.text or objective.id)
            item.setData(Qt.ItemDataRole.UserRole, objective.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if objective.id in chosen else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.setEnabled(bool(objectives))
        self._loading = False

    def selected_ids(self) -> list[str]:
        ids = []
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(item.data(Qt.ItemDataRole.UserRole))
        return ids

    def _item_changed(self, _item) -> None:
        if not self._loading:
            self.changed.emit(self.selected_ids())


class ObjectivesPanel(QWidget):
    """Edit the current lesson's learning objectives."""

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("ObjectivesField")
        self._holder = holder
        self._loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.list = QListWidget()
        self.list.setObjectName("ObjectiveList")
        self.list.setMaximumHeight(88)
        row = QHBoxLayout()
        self.text = QLineEdit()
        self.text.setObjectName("ObjectiveText")
        self.text.setPlaceholderText("New objective")
        self.text.returnPressed.connect(self.add_objective)
        add = QPushButton("Add")
        add.setObjectName("AddObjective")
        add.clicked.connect(self.add_objective)
        remove = QPushButton("Remove")
        remove.setObjectName("RemoveObjective")
        remove.clicked.connect(self.remove_objective)
        row.addWidget(self.text, 1)
        row.addWidget(add)
        row.addWidget(remove)
        layout.addWidget(self.list)
        layout.addLayout(row)

    @property
    def document(self):
        return self._holder.document

    def refresh(self) -> None:
        self._loading = True
        self.list.clear()
        document = self.document
        enabled = document is not None
        self.setEnabled(enabled)
        if document is not None:
            for objective in document.lesson.objectives:
                item = QListWidgetItem(objective.text or objective.id)
                item.setData(Qt.ItemDataRole.UserRole, objective.id)
                self.list.addItem(item)
        self._loading = False

    def add_objective(self) -> None:
        document = self.document
        text = self.text.text().strip()
        if document is None or not text:
            return
        lesson = document.lesson
        objective = Objective(id=new_id("objective"), text=text)
        document.edit("Add objective", lambda: lesson.objectives.append(objective))
        self.text.clear()

    def remove_objective(self) -> None:
        document = self.document
        item = self.list.currentItem()
        if document is None or item is None:
            return
        objective_id = item.data(Qt.ItemDataRole.UserRole)
        lesson = document.lesson

        def drop() -> None:
            lesson.objectives = [objective for objective in lesson.objectives if objective.id != objective_id]

        document.edit("Remove objective", drop)


class WarningsPanel(QWidget):
    """Show objective warnings that do not block saving."""

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("ObjectiveWarnings")
        self._holder = holder
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.list = QListWidget()
        self.list.setObjectName("ObjectiveWarningList")
        self.list.setMaximumHeight(72)
        layout.addWidget(self.list)

    def refresh(self) -> None:
        self.list.clear()
        document = self._holder.document
        warnings = objective_warnings(document.course) if document is not None else []
        for warning in warnings:
            self.list.addItem(warning)
        self.setVisible(bool(warnings))
        return warnings
