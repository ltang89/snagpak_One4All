"""Screenshot stage: drag and resize the hotspot and blur masks."""

from __future__ import annotations

from elearn.model import Mask, Rect, SimMask
from one4all.course_editor.ops import HOTSPOT, fit_rect, regions, set_region
from one4all.qt import QColor, QPainter, QPen, QPixmap, QRectF, Qt, Signal
from one4all.qt import QWidget

HANDLE = 8
HOTSPOT_COLOR = QColor("#e8710a")
MASK_COLOR = QColor("#1a73e8")
HIDDEN_COLOR = QColor("#9aa0a6")


class StepStage(QWidget):
    """Shows one step screenshot with its hotspot and the masks that cover it."""

    region_committed = Signal(str, object)
    region_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StepStage")
        self.setMinimumSize(360, 280)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._pixmap = QPixmap()
        self._sim = None
        self._step = None
        self._selected = HOTSPOT
        self._drag = None

    def show_step(self, sim, step, image_path) -> None:
        self._sim = sim
        self._step = step
        self._pixmap = QPixmap(str(image_path)) if image_path else QPixmap()
        if self._selected not in self._regions():
            self._selected = HOTSPOT
        self.update()

    def selected_key(self) -> str:
        return self._selected

    def select_region(self, key: str) -> None:
        if key in self._regions():
            self._selected = key
            self.region_selected.emit(key)
            self.update()

    def nudge(self, dx: float, dy: float, *, resize: bool = False) -> None:
        region = self._regions().get(self._selected)
        if region is None or self._pixmap.isNull():
            return
        if resize:
            rect = fit_rect(region.x, region.y, region.w + dx, region.h + dy, self._bounds())
        else:
            rect = fit_rect(region.x + dx, region.y + dy, region.w, region.h, self._bounds())
        self.region_committed.emit(self._selected, rect)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#2b2f33"))
        target = self._image_rect()
        if self._pixmap.isNull() or target.isEmpty():
            painter.setPen(QColor("#d0d7de"))
            painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), "No screenshot")
            return
        painter.drawPixmap(target.toRect(), self._pixmap)
        for key, region in self._regions().items():
            self._paint_region(painter, key, region, target)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._step is None:
            return
        self.setFocus()
        point = self._to_image(event.position())
        hit = self._hit(point)
        if hit is None:
            return
        key, mode = hit
        self.select_region(key)
        region = self._regions()[key]
        self._drag = {
            "key": key,
            "mode": mode,
            "origin": point,
            "start": Rect(region.x, region.y, region.w, region.h),
        }

    def mouseMoveEvent(self, event) -> None:
        if self._drag is None:
            return
        point = self._to_image(event.position())
        start = self._drag["start"]
        dx = point[0] - self._drag["origin"][0]
        dy = point[1] - self._drag["origin"][1]
        if self._drag["mode"] == "move":
            rect = fit_rect(start.x + dx, start.y + dy, start.w, start.h, self._bounds())
        else:
            rect = fit_rect(start.x, start.y, start.w + dx, start.h + dy, self._bounds())
        set_region(self._regions()[self._drag["key"]], rect)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag is None:
            return
        key = self._drag["key"]
        region = self._regions()[key]
        rect = Rect(region.x, region.y, region.w, region.h)
        start = self._drag["start"]
        self._drag = None
        if (rect.x, rect.y, rect.w, rect.h) != (start.x, start.y, start.w, start.h):
            # Restore the pre-drag geometry; the document edit applies the new one.
            set_region(region, start)
            self.region_committed.emit(key, rect)
        else:
            self.update()

    def keyPressEvent(self, event) -> None:
        arrows = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        delta = arrows.get(event.key())
        if delta is None:
            super().keyPressEvent(event)
            return
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ControlModifier else 1
        resize = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.nudge(delta[0] * step, delta[1] * step, resize=resize)
        event.accept()

    def _regions(self) -> dict:
        if self._sim is None or self._step is None:
            return {}
        return regions(self._sim, self._step)

    def _bounds(self) -> tuple[float, float]:
        return float(max(1, self._pixmap.width())), float(max(1, self._pixmap.height()))

    def _image_rect(self) -> QRectF:
        if self._pixmap.isNull():
            return QRectF()
        area = self.rect().adjusted(8, 8, -8, -8)
        scaled = self._pixmap.size()
        scaled.scale(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = area.x() + (area.width() - scaled.width()) / 2
        y = area.y() + (area.height() - scaled.height()) / 2
        return QRectF(x, y, scaled.width(), scaled.height())

    def _to_image(self, pos) -> tuple[float, float]:
        target = self._image_rect()
        if target.isEmpty() or self._pixmap.isNull():
            return 0.0, 0.0
        x = (pos.x() - target.x()) * self._pixmap.width() / target.width()
        y = (pos.y() - target.y()) * self._pixmap.height() / target.height()
        return x, y

    def _to_view(self, region, target: QRectF) -> QRectF:
        sx = target.width() / self._pixmap.width()
        sy = target.height() / self._pixmap.height()
        return QRectF(
            target.x() + region.x * sx,
            target.y() + region.y * sy,
            region.w * sx,
            region.h * sy,
        )

    def _hit(self, point: tuple[float, float]):
        # Prefer the selected region, then masks, then the hotspot.
        keys = [self._selected, *[key for key in self._regions() if key != HOTSPOT], HOTSPOT]
        seen = set()
        for key in keys:
            if key in seen or key not in self._regions():
                continue
            seen.add(key)
            region = self._regions()[key]
            handle = QRectF(region.x + region.w - HANDLE, region.y + region.h - HANDLE, HANDLE * 2, HANDLE * 2)
            if handle.contains(point[0], point[1]):
                return key, "resize"
            if region.x <= point[0] <= region.x + region.w and region.y <= point[1] <= region.y + region.h:
                return key, "move"
        return None

    def _paint_region(self, painter: QPainter, key: str, region, target: QRectF) -> None:
        box = self._to_view(region, target)
        hidden = isinstance(region, SimMask) and region.id in (self._step.opt_out_masks or [])
        if key == HOTSPOT:
            color = HOTSPOT_COLOR
        elif hidden:
            color = HIDDEN_COLOR
        else:
            color = MASK_COLOR
        painter.setPen(QPen(color, 3 if key == self._selected else 2))
        fill = QColor(color)
        fill.setAlpha(50 if key != HOTSPOT else 35)
        painter.setBrush(fill)
        painter.drawRect(box)
        painter.fillRect(QRectF(box.right() - 5, box.bottom() - 5, 10, 10), color)
        if isinstance(region, (Mask, SimMask)):
            painter.setPen(QColor("white"))
            painter.drawText(box.adjusted(4, 2, -4, -2), "Blur" if region.style == "blur" else "Pixelate")
