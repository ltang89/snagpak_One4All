"""Right-hand simulation step settings."""

from __future__ import annotations

from elearn.model import SIM_ACTIONS, Mask, SimMask
from one4all.course_editor.ops import (
    HOTSPOT,
    add_mask,
    delete_steps,
    fit_rect,
    parse_answers,
    regions,
    remove_mask,
    reorder_steps,
    set_action,
    set_every_step,
    set_mask_hidden,
    set_region,
)
from one4all.course_editor.stage import StepStage
from one4all.qt import Qt, Signal
from one4all.qt import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ACTION_LABELS = {
    "click": "Click",
    "double_click": "Double click",
    "right_click": "Right click",
    "type": "Type",
    "key": "Key",
}


class SimPanel(QWidget):
    """Storyline-style settings for the selected simulation step."""

    status = Signal(str)
    replace_requested = Signal()
    rerecord_requested = Signal(str, str)

    def __init__(self, document_holder, parent=None):
        super().__init__(parent)
        self.setObjectName("SimPanel")
        self._holder = document_holder
        self._loading = False
        self.stage = StepStage()
        self.steps = QListWidget()
        self.steps.setObjectName("StepList")
        self.steps.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.steps.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.steps.currentRowChanged.connect(self._step_row_changed)
        self.steps.model().rowsMoved.connect(self._steps_reordered)

        self.action = QComboBox()
        for action in SIM_ACTIONS:
            self.action.addItem(ACTION_LABELS[action], action)
        self.action.currentIndexChanged.connect(self._action_changed)
        self.key = QLineEdit()
        self.key.setObjectName("StepKey")
        self.key.editingFinished.connect(self._key_changed)
        self.caption = QLineEdit()
        self.caption.setObjectName("StepCaption")
        self.caption.textEdited.connect(self._caption_edited)
        self.hint = QLineEdit()
        self.hint.setObjectName("StepHint")
        self.hint.textEdited.connect(self._hint_edited)
        self.answers = QPlainTextEdit()
        self.answers.setObjectName("StepAnswers")
        self.answers.setPlaceholderText("One accepted answer per line. Matching ignores case and extra spaces.")
        self.answers.textChanged.connect(self._answers_changed)
        self.field_name = QLineEdit()
        self.field_name.setObjectName("StepFieldName")
        self.field_name.textEdited.connect(self._field_edited)

        self.mask_list = QListWidget()
        self.mask_list.setObjectName("MaskList")
        self.mask_list.currentRowChanged.connect(self._mask_row_changed)
        self.every_step = QCheckBox("Apply on every step")
        self.every_step.toggled.connect(self._every_step_toggled)
        self.hidden_here = QCheckBox("Hide this mask on this step")
        self.hidden_here.toggled.connect(self._hidden_toggled)
        self.style = QComboBox()
        self.style.addItem("Blur", "blur")
        self.style.addItem("Pixelate", "pixelate")
        self.style.currentIndexChanged.connect(self._style_changed)

        form = QFormLayout()
        form.addRow("Action", self.action)
        form.addRow("Key", self.key)
        form.addRow("Caption", self.caption)
        form.addRow("Hint", self.hint)
        form.addRow("Field name", self.field_name)
        form.addRow("Accepted answers", self.answers)

        buttons = QHBoxLayout()
        self.replace_btn = QPushButton("Replace screen")
        self.replace_btn.setObjectName("ReplaceScreen")
        self.replace_btn.clicked.connect(self.replace_requested.emit)
        self.rerecord_btn = QPushButton("Re-record range")
        self.rerecord_btn.setObjectName("RerecordRange")
        self.rerecord_btn.clicked.connect(self._rerecord)
        self.delete_btn = QPushButton("Delete step")
        self.delete_btn.clicked.connect(self._delete_steps)
        buttons.addWidget(self.replace_btn)
        buttons.addWidget(self.rerecord_btn)
        buttons.addWidget(self.delete_btn)

        mask_buttons = QHBoxLayout()
        add_mask_btn = QPushButton("Add mask")
        add_mask_btn.clicked.connect(self._add_mask)
        remove_mask_btn = QPushButton("Remove mask")
        remove_mask_btn.clicked.connect(self._remove_mask)
        mask_buttons.addWidget(add_mask_btn)
        mask_buttons.addWidget(remove_mask_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Steps"))
        self.steps.setMaximumHeight(140)
        layout.addWidget(self.steps)
        layout.addWidget(self.stage, 1)
        layout.addLayout(form)
        layout.addWidget(QLabel("Masks"))
        layout.addWidget(self.mask_list)
        layout.addWidget(self.style)
        layout.addWidget(self.every_step)
        layout.addWidget(self.hidden_here)
        layout.addLayout(mask_buttons)
        layout.addLayout(buttons)

        self.stage.region_committed.connect(self._region_committed)
        self.stage.region_selected.connect(self._region_selected)

    @property
    def document(self):
        return self._holder.document

    def refresh(self) -> None:
        document = self.document
        sim = document.block if document and document.block and document.block.type == "sim" else None
        self.setVisible(sim is not None)
        if sim is None:
            return
        self._loading = True
        current = document.selection.step
        self.steps.clear()
        for index, step in enumerate(sim.steps, start=1):
            item = QListWidgetItem(f"{index}. {step.caption or step.action}")
            item.setData(Qt.ItemDataRole.UserRole, step.id)
            self.steps.addItem(item)
            if step.id == current:
                self.steps.setCurrentItem(item)
        if self.steps.currentRow() < 0 and self.steps.count():
            self.steps.setCurrentRow(0)
        self._loading = False
        self._load_step()

    def focus_caption(self) -> None:
        self.caption.setFocus()
        self.caption.selectAll()

    def select_relative_step(self, delta: int) -> None:
        row = self.steps.currentRow() + delta
        if 0 <= row < self.steps.count():
            self.steps.setCurrentRow(row)

    def _step_row_changed(self, row: int) -> None:
        if self._loading or row < 0 or self.document is None:
            return
        step_id = self.steps.item(row).data(Qt.ItemDataRole.UserRole)
        self.document.select_step(step_id)

    def _steps_reordered(self, *_args) -> None:
        if self._loading or self.document is None or self.document.block is None:
            return
        ids = [self.steps.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.steps.count())]
        sim = self.document.block
        self.document.edit("Reorder steps", lambda: reorder_steps(sim, ids))

    def _load_step(self) -> None:
        document = self.document
        step = document.step if document else None
        sim = document.block if document else None
        if step is None or sim is None:
            return
        self._loading = True
        self.action.setCurrentIndex(max(0, self.action.findData(step.action)))
        self.key.setText(step.key)
        self.key.setEnabled(step.action == "key")
        self.caption.setText(step.caption)
        self.hint.setText(step.hint)
        self.answers.setPlainText("\n".join(answer for answer in step.accepted_answers if answer))
        self.answers.setEnabled(step.action == "type")
        self.field_name.setText(step.field_name)
        self.field_name.setEnabled(step.action == "type")
        image = document.folder / step.screenshot
        self.stage.show_step(sim, step, image if image.is_file() else "")
        self._fill_masks()
        self._loading = False

    def _fill_masks(self) -> None:
        document = self.document
        step = document.step
        sim = document.block
        self.mask_list.clear()
        for key, region in regions(sim, step).items():
            if key == HOTSPOT:
                continue
            label = "This step" if key.startswith("step:") else "Every step"
            if isinstance(region, SimMask) and region.id in step.opt_out_masks:
                label += " (hidden here)"
            item = QListWidgetItem(f"{label}: {region.style}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.mask_list.addItem(item)
        self._sync_mask_controls()

    def _mask_row_changed(self, row: int) -> None:
        if row < 0:
            self.stage.select_region(HOTSPOT)
            self._sync_mask_controls()
            return
        key = self.mask_list.item(row).data(Qt.ItemDataRole.UserRole)
        self.stage.select_region(key)
        self._sync_mask_controls()

    def _region_selected(self, key: str) -> None:
        if key == HOTSPOT:
            self.mask_list.clearSelection()
            self.mask_list.setCurrentRow(-1)
        else:
            for row in range(self.mask_list.count()):
                if self.mask_list.item(row).data(Qt.ItemDataRole.UserRole) == key:
                    self.mask_list.setCurrentRow(row)
                    break
        self._sync_mask_controls()

    def _sync_mask_controls(self) -> None:
        document = self.document
        key = self.stage.selected_key()
        is_mask = key != HOTSPOT and document is not None and document.step is not None
        self.every_step.setEnabled(is_mask)
        self.style.setEnabled(is_mask)
        self.hidden_here.setEnabled(False)
        if not is_mask:
            return
        region = regions(document.block, document.step)[key]
        self._loading = True
        self.every_step.setChecked(isinstance(region, SimMask))
        self.style.setCurrentIndex(max(0, self.style.findData(region.style)))
        if isinstance(region, SimMask):
            self.hidden_here.setEnabled(True)
            self.hidden_here.setChecked(region.id in document.step.opt_out_masks)
        self._loading = False

    def _region_committed(self, key: str, rect) -> None:
        document = self.document
        step = document.step
        sim = document.block
        if step is None:
            return

        def change():
            region = regions(sim, step)[key]
            image = document.folder / step.screenshot
            from one4all.qt import QPixmap

            pixmap = QPixmap(str(image))
            bounds = (float(max(1, pixmap.width())), float(max(1, pixmap.height())))
            set_region(region, fit_rect(rect.x, rect.y, rect.w, rect.h, bounds))

        label = "Move hotspot" if key == HOTSPOT else "Move mask"
        document.edit(label, change, merge=f"region:{step.id}:{key}")
        self.stage.show_step(sim, document.step, document.folder / document.step.screenshot)

    def _action_changed(self) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        step = self.document.step
        action = self.action.currentData()
        self.document.edit("Change action", lambda: set_action(step, action))

    def _key_changed(self) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        step = self.document.step
        text = self.key.text().strip()
        self.document.edit("Change key", lambda: setattr(step, "key", text or "Enter"))

    def _caption_edited(self, text: str) -> None:
        self._text_edit("caption", text, "Edit caption")

    def _hint_edited(self, text: str) -> None:
        self._text_edit("hint", text, "Edit hint")

    def _field_edited(self, text: str) -> None:
        self._text_edit("field_name", text, "Edit field name")

    def _text_edit(self, field: str, text: str, label: str) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        step = self.document.step
        self.document.edit(label, lambda: setattr(step, field, text), merge=f"{field}:{step.id}")

    def _answers_changed(self) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        step = self.document.step
        if step.action != "type":
            return
        answers = parse_answers(self.answers.toPlainText())
        self.document.edit("Edit answers", lambda: setattr(step, "accepted_answers", answers), merge=f"answers:{step.id}")

    def _add_mask(self) -> None:
        document = self.document
        step = document.step
        sim = document.block
        if step is None:
            return
        rect = fit_rect(step.hotspot.x, step.hotspot.y, max(24, step.hotspot.w), max(16, step.hotspot.h), self.stage._bounds())

        def change():
            add_mask(sim, step, rect, every_step=False)

        document.edit("Add mask", change)

    def _remove_mask(self) -> None:
        document = self.document
        key = self.stage.selected_key()
        if key == HOTSPOT or document.step is None:
            self.status.emit("Select a mask to remove.")
            return
        step = document.step
        sim = document.block
        document.edit("Remove mask", lambda: remove_mask(sim, step, key))

    def _every_step_toggled(self, checked: bool) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        key = self.stage.selected_key()
        if key == HOTSPOT:
            return
        step = self.document.step
        sim = self.document.block
        document = self.document

        def change():
            document_key = set_every_step(sim, step, key, checked)
            self.stage.select_region(document_key)

        document.edit("Change mask scope", change)

    def _hidden_toggled(self, checked: bool) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        key = self.stage.selected_key()
        region = regions(self.document.block, self.document.step).get(key)
        if not isinstance(region, SimMask):
            return
        step = self.document.step
        self.document.edit("Hide mask on step", lambda: set_mask_hidden(step, region.id, checked))

    def _style_changed(self) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        key = self.stage.selected_key()
        region = regions(self.document.block, self.document.step).get(key)
        if not isinstance(region, (Mask, SimMask)):
            return
        style = self.style.currentData()
        self.document.edit("Change mask style", lambda: setattr(region, "style", style))

    def _delete_steps(self) -> None:
        document = self.document
        sim = document.block
        chosen = document.selected_steps
        if not chosen:
            return
        ids = {step.id for step in chosen}
        try:
            document.edit("Delete step", lambda: delete_steps(sim, ids))
        except ValueError as exc:
            self.status.emit(str(exc))

    def _rerecord(self) -> None:
        document = self.document
        steps = document.selected_steps
        if not steps:
            self.status.emit("Select the steps to re-record.")
            return
        self.rerecord_requested.emit(steps[0].id, steps[-1].id)
