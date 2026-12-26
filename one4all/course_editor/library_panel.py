"""Screenshot library list, replacement report, and similar-screen cards."""

from __future__ import annotations

from pathlib import Path

from elearn.library import ReplaceReport, usages
from elearn.similar import Suggestion
from one4all.qt import Qt, Signal
from one4all.qt import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPixmap,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class LibraryPanel(QWidget):
    """Assets in the open course, with how many steps and images use each one."""

    replace_requested = Signal()
    similar_requested = Signal()
    adopt_requested = Signal()

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("AssetsPanel")
        self._holder = holder
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.list = QListWidget()
        self.list.setObjectName("AssetList")
        self.list.setMaximumHeight(110)
        buttons = QHBoxLayout()
        self.replace_btn = QPushButton("Replace")
        self.replace_btn.setObjectName("ReplaceAsset")
        self.replace_btn.clicked.connect(self.replace_requested.emit)
        self.similar_btn = QPushButton("Similar screens")
        self.similar_btn.setObjectName("FindSimilar")
        self.similar_btn.clicked.connect(self.similar_requested.emit)
        buttons.addWidget(self.replace_btn)
        buttons.addWidget(self.similar_btn)
        self.adopt_btn = QPushButton("Add screenshots to library")
        self.adopt_btn.setObjectName("AdoptScreenshots")
        self.adopt_btn.clicked.connect(self.adopt_requested.emit)
        self.status = QLabel("")
        self.status.setObjectName("LibraryStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.list)
        layout.addLayout(buttons)
        layout.addWidget(self.adopt_btn)
        layout.addWidget(self.status)

    @property
    def document(self):
        return self._holder.document

    def selected_asset_id(self) -> str:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else ""

    def refresh(self) -> None:
        current = self.selected_asset_id()
        self.list.clear()
        document = self.document
        assets = document.course.assets if document is not None else []
        for asset in assets:
            count = len(usages(document.course, asset.id))
            item = QListWidgetItem(f"{asset.id}  ·  {count} use{'s' if count != 1 else ''}")
            item.setData(Qt.ItemDataRole.UserRole, asset.id)
            item.setToolTip(asset.file)
            self.list.addItem(item)
            if asset.id == current:
                self.list.setCurrentItem(item)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        needs_adopt = bool(document and _needs_adopt(document.course))
        self.adopt_btn.setVisible(needs_adopt)
        self.replace_btn.setEnabled(bool(assets))
        self.similar_btn.setEnabled(len(assets) > 1)
        if document is None:
            self.status.setText("")
        elif needs_adopt:
            self.status.setText("This course still uses screenshot paths.")
        elif not assets:
            self.status.setText("No screenshots in the library yet.")
        else:
            self.status.setText(f"{len(assets)} screenshots")


def _needs_adopt(course) -> bool:
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "image" and block.src and not block.asset:
                return True
            if block.type != "sim":
                continue
            if any(step.screenshot and not step.asset for step in block.steps):
                return True
    return False


class ReplaceReportDialog(QDialog):
    """Show which hotspots changed after a library replacement."""

    def __init__(self, report: ReplaceReport, parent=None):
        super().__init__(parent)
        self.setObjectName("ReplaceReportDialog")
        self.setWindowTitle("Screenshot replaced")
        layout = QVBoxLayout(self)
        summary = QLabel(
            f"Updated {len(report.updated_assets)} screenshot"
            f"{'' if len(report.updated_assets) == 1 else 's'}."
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)
        flags = QListWidget()
        flags.setObjectName("HotspotFlags")
        if report.hotspot_flags:
            for flag in report.hotspot_flags:
                flags.addItem(f"{flag.step_id}: {flag.reason}")
        else:
            flags.addItem("No hotspot pixels changed.")
        if report.skipped_assets:
            flags.addItem("Left unchanged: " + ", ".join(report.skipped_assets))
        layout.addWidget(flags)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class SuggestionCard(QWidget):
    """Two similar screens, with Link and Not the same."""

    linked = Signal(str, str)
    rejected = Signal(str, str)

    def __init__(self, suggestion: Suggestion, left: Path, right: Path, parent=None):
        super().__init__(parent)
        self.setObjectName("SuggestionCard")
        self.suggestion = suggestion
        layout = QVBoxLayout(self)
        pictures = QHBoxLayout()
        pictures.addWidget(_picture(left, suggestion.asset_id))
        pictures.addWidget(_picture(right, suggestion.match_id))
        layout.addLayout(pictures)
        detail = QLabel(
            f"{suggestion.confidence}: distance {suggestion.distance}, "
            f"changed tiles {suggestion.changed_share:.0%}"
        )
        detail.setObjectName("SuggestionDetail")
        layout.addWidget(detail)
        buttons = QHBoxLayout()
        link = QPushButton("Link")
        link.setObjectName("LinkSuggestion")
        link.clicked.connect(lambda: self.linked.emit(suggestion.asset_id, suggestion.match_id))
        other = QPushButton("Not the same")
        other.setObjectName("NotTheSame")
        other.clicked.connect(lambda: self.rejected.emit(suggestion.asset_id, suggestion.match_id))
        buttons.addWidget(link)
        buttons.addWidget(other)
        layout.addLayout(buttons)


class SuggestionsDialog(QDialog):
    """Side-by-side similar screens. Matching itself runs before this dialog opens."""

    def __init__(self, suggestions: list[Suggestion], course, folder: Path, parent=None):
        super().__init__(parent)
        self.setObjectName("SuggestionsDialog")
        self.setWindowTitle("Similar screens")
        self.resize(720, 420)
        self._suggestions = list(suggestions)
        self._course = course
        self._folder = Path(folder)
        layout = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.scroll.setWidget(self.body)
        layout.addWidget(self.scroll, 1)
        row = QHBoxLayout()
        self.link_all = QPushButton("Link all")
        self.link_all.setObjectName("LinkAll")
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(self.link_all)
        row.addStretch()
        row.addWidget(close)
        layout.addLayout(row)
        self.link_all.clicked.connect(self._link_all)
        self.cards: list[SuggestionCard] = []
        self.on_link = None
        self.on_reject = None
        self._rebuild()

    def _rebuild(self) -> None:
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.cards = []
        if not self._suggestions:
            self.body_layout.addWidget(QLabel("No similar screens."))
            self.link_all.setEnabled(False)
            return
        self.link_all.setEnabled(True)
        by_id = {asset.id: asset for asset in self._course.assets}
        for suggestion in self._suggestions:
            left = by_id.get(suggestion.asset_id)
            right = by_id.get(suggestion.match_id)
            if left is None or right is None:
                continue
            card = SuggestionCard(
                suggestion,
                self._folder / left.file,
                self._folder / right.file,
            )
            card.linked.connect(self._linked)
            card.rejected.connect(self._rejected)
            self.body_layout.addWidget(card)
            self.cards.append(card)
        self.body_layout.addStretch()

    def _linked(self, asset_id: str, match_id: str) -> None:
        if self.on_link is not None:
            self.on_link(asset_id, match_id)
        self._suggestions = [
            item for item in self._suggestions if {item.asset_id, item.match_id} != {asset_id, match_id}
        ]
        self._rebuild()

    def _rejected(self, asset_id: str, match_id: str) -> None:
        if self.on_reject is not None:
            self.on_reject(asset_id, match_id)
        self._suggestions = [
            item for item in self._suggestions if {item.asset_id, item.match_id} != {asset_id, match_id}
        ]
        self._rebuild()

    def _link_all(self) -> None:
        for suggestion in list(self._suggestions):
            if self.on_link is not None:
                self.on_link(suggestion.asset_id, suggestion.match_id)
        self._suggestions = []
        self._rebuild()


def _picture(path: Path, caption: str) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    image = QLabel()
    image.setObjectName("SuggestionImage")
    image.setAlignment(Qt.AlignmentFlag.AlignCenter)
    pixmap = QPixmap(str(path))
    if not pixmap.isNull():
        image.setPixmap(pixmap.scaled(320, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    layout.addWidget(image)
    layout.addWidget(QLabel(caption))
    return box
