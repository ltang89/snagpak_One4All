"""Simulation step settings beside the large step canvas."""

from __future__ import annotations

from elearn.model import SIM_ACTIONS, Mask, SimMask
from one4all.course_editor.objectives import ObjectiveTagPicker, course_objectives
from one4all.course_editor.ops import (
    HOTSPOT,
    add_mask,
    blank_step,
    delete_steps,
    fit_rect,
    import_media,
    parse_answers,
    regions,
    remove_mask,
    set_action,
    set_every_step,
    set_mask_hidden,
    set_region,
)
from one4all.qt import Qt, Signal
from one4all.qt import (
    QCheckBox,
    QComboBox,
    QFileDialog,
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
    """Caption, action, answers, and masks for the selected step."""

    status = Signal(str)
    replace_requested = Signal()
    rerecord_requested = Signal(str, str)

    def __init__(self, document_holder, stage, filmstrip, parent=None):
        super().__init__(parent)
        self.setObjectName("SimPanel")
        self.setMinimumWidth(280)
        self.setMaximumWidth(360)
        self._holder = document_holder
        self.stage = stage
        self.filmstrip = filmstrip
        self._loading = False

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
        self.answers.setPlaceholderText("One accepted answer per line")
        self.answers.setMaximumHeight(72)
        self.answers.textChanged.connect(self._answers_changed)
        self.field_name = QLineEdit()
        self.field_name.setObjectName("StepFieldName")
        self.field_name.textEdited.connect(self._field_edited)
        self.objectives = ObjectiveTagPicker()
        self.objectives.setObjectName("StepObjectives")
        self.objectives.changed.connect(self._objectives_changed)

        self.mask_list = QListWidget()
        self.mask_list.setObjectName("MaskList")
        self.mask_list.setMaximumHeight(88)
        self.mask_list.currentRowChanged.connect(self._mask_row_changed)
        self.every_step = QCheckBox("Show on every step")
        self.every_step.toggled.connect(self._every_step_toggled)
        self.hidden_here = QCheckBox("Hide on this step")
        self.hidden_here.toggled.connect(self._hidden_toggled)
        self.style = QComboBox()
        self.style.addItem("Blur", "blur")
        self.style.addItem("Pixelate", "pixelate")
        self.style.currentIndexChanged.connect(self._style_changed)

        form = QFormLayout()
        form.setSpacing(8)
        form.addRow("Action", self.action)
        form.addRow("Key", self.key)
        form.addRow("Caption", self.caption)
        form.addRow("Hint", self.hint)
        form.addRow("Field name", self.field_name)
        form.addRow("Accepted answers", self.answers)
        form.addRow("Test Me objectives", self.objectives)

        step_buttons = QHBoxLayout()
        choose = QPushButton("Choose image")
        choose.setObjectName("ChooseStepImage")
        choose.clicked.connect(self._choose_image)
        add_step = QPushButton("Add step")
        add_step.setObjectName("AddStep")
        add_step.clicked.connect(self._add_step)
        step_buttons.addWidget(choose)
        step_buttons.addWidget(add_step)

        buttons = QHBoxLayout()
        self.replace_btn = QPushButton("Replace screen")
        self.replace_btn.setObjectName("ReplaceScreen")
        self.replace_btn.clicked.connect(self.replace_requested.emit)
        self.rerecord_btn = QPushButton("Re-record")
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

        self.empty = QLabel("Select a simulation step to set its action, caption, and masks.")
        self.empty.setObjectName("EmptyState")
        self.empty.setWordWrap(True)
        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        heading = QLabel("Step settings")
        heading.setObjectName("PanelHeading")
        body.addWidget(heading)
        body.addLayout(form)
        body.addLayout(step_buttons)
        masks_label = QLabel("Masks")
        masks_label.setObjectName("SectionLabel")
        body.addWidget(masks_label)
        body.addWidget(self.mask_list)
        body.addWidget(self.style)
        body.addWidget(self.every_step)
        body.addWidget(self.hidden_here)
        body.addLayout(mask_buttons)
        body.addStretch()
        body.addLayout(buttons)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(8)
        layout.addWidget(self.empty)
        layout.addWidget(self.body, 1)

        self.stage.region_committed.connect(self._region_committed)
        self.stage.region_selected.connect(self._region_selected)

    @property
    def document(self):
        return self._holder.document

    def refresh(self) -> None:
        document = self.document
        sim = document.block if document and document.block and document.block.type == "sim" else None
        self.empty.setVisible(sim is None)
        self.body.setVisible(sim is not None)
        if sim is None:
            return
        self._load_step()

    def focus_caption(self) -> None:
        self.caption.setFocus()
        self.caption.selectAll()

    def select_relative_step(self, delta: int) -> None:
        self.filmstrip.select_relative(delta)

    def _show_text(self, field, value: str) -> None:
        if field.text() != value:
            field.setText(value)

    def _load_step(self) -> None:
        document = self.document
        step = document.step if document else None
        sim = document.block if document else None
        if step is None or sim is None:
            return
        self._loading = True
        self.action.setCurrentIndex(max(0, self.action.findData(step.action)))
        fields = (self.key, self.caption, self.hint, self.answers, self.field_name)
        blocked = [field.blockSignals(True) for field in fields]
        self._show_text(self.key, step.key)
        self.key.setEnabled(step.action == "key")
        self._show_text(self.caption, step.caption)
        self._show_text(self.hint, step.hint)
        answers = "\n".join(answer for answer in step.accepted_answers if answer)
        if self.answers.toPlainText() != answers:
            self.answers.setPlainText(answers)
        self.answers.setEnabled(step.action == "type")
        self._show_text(self.field_name, step.field_name)
        self.field_name.setEnabled(step.action == "type")
        for field, was_blocked in zip(fields, blocked):
            field.blockSignals(was_blocked)
        self.objectives.set_objectives(course_objectives(document.course), step.objectives)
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
        region = regions(document.block, document.step).get(key)
        if region is None:
            return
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

    def _objectives_changed(self, ids: list[str]) -> None:
        if self._loading or self.document is None or self.document.step is None:
            return
        step = self.document.step
        self.document.edit("Tag step objectives", lambda: setattr(step, "objectives", list(ids)))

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

    def _choose_image(self) -> None:
        document = self.document
        step = document.step if document else None
        if step is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Choose screenshot", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        src = import_media(document.media_dir, path)
        document.edit("Choose screenshot", lambda: setattr(step, "screenshot", src))

    def _add_step(self) -> None:
        document = self.document
        sim = document.block if document else None
        if sim is None or sim.type != "sim":
            return
        step = blank_step(document.media_dir)
        from one4all.course_editor.document import Selection

        document.edit(
            "Add step",
            lambda: sim.steps.append(step),
            select=Selection(document.lesson.id, sim.id, step.id),
        )

    def _add_mask(self) -> None:
        document = self.document
        step = document.step
        sim = document.block
        if step is None:
            return
        rect = fit_rect(step.hotspot.x, step.hotspot.y, max(24, step.hotspot.w), max(16, step.hotspot.h), self.stage._bounds())
        document.edit("Add mask", lambda: add_mask(sim, step, rect, every_step=False))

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

        def change():
            self.stage.select_region(set_every_step(sim, step, key, checked))

        self.document.edit("Change mask scope", change)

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
