"""Show a storyboard import report before any edit is applied."""

from __future__ import annotations

from elearn.storyboard import ImportReport
from one4all.qt import QDialog, QDialogButtonBox, QLabel, QListWidget, QVBoxLayout


class StoryboardReportDialog(QDialog):
    """List storyboard changes and conflicts. Apply stays off until the author confirms."""

    def __init__(self, report: ImportReport, parent=None):
        super().__init__(parent)
        self.setObjectName("StoryboardReportDialog")
        self.setWindowTitle("Storyboard edits")
        self.resize(520, 360)
        layout = QVBoxLayout(self)
        changes = [change for change in report.changes if change.status == "apply"]
        conflicts = [change for change in report.changes if change.status == "conflict"]
        missing = [change for change in report.changes if change.status == "missing"]
        layout.addWidget(QLabel(f"{len(changes)} change(s), {len(conflicts)} conflict(s)."))
        self.change_list = QListWidget()
        self.change_list.setObjectName("StoryboardChanges")
        for change in changes:
            self.change_list.addItem(f"Change: {change.label}: {change.after}")
        layout.addWidget(QLabel("Changes"))
        layout.addWidget(self.change_list)
        self.conflict_list = QListWidget()
        self.conflict_list.setObjectName("StoryboardConflicts")
        for change in conflicts:
            self.conflict_list.addItem(f"Conflict: {change.label}")
        for change in missing:
            self.conflict_list.addItem(f"Missing: {change.label}")
        layout.addWidget(QLabel("Conflicts"))
        layout.addWidget(self.conflict_list)
        buttons = QDialogButtonBox()
        self.apply_button = buttons.addButton("Apply changes", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setObjectName("ApplyStoryboard")
        self.apply_button.setEnabled(bool(changes))
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
