"""Screenshot stage: zoom, then drag and resize the hotspot and masks."""

from __future__ import annotations

from elearn.model import Mask, Rect, SimMask
from one4all.course_editor.ops import HOTSPOT, fit_rect, regions, set_region
from one4all.qt import QColor, QPainter, QPen, QPixmap, QRectF, Qt, Signal
from one4all.qt import QScrollArea, QWidget

HANDLE = 10
HOTSPOT_COLOR = QColor("#e8710a")
MASK_COLOR = QColor("#1a73e8")
HIDDEN_COLOR = QColor("#9aa0a6")
MIN_ZOOM = 0.1
MAX_ZOOM = 4.0


class StepStage(QWidget):
    """One step screenshot. Hotspot and masks are edited directly on the image."""

    region_committed = Signal(str, object)
    region_selected = Signal(str)
    zoom_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StepStage")
        self.setMinimumSize(480, 320)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._pixmap = QPixmap()
        self._sim = None
        self._step = None
        self._selected = HOTSPOT
        self._drag = None
        self._zoom = 1.0
        self._fit = True

    def show_step(self, sim, step, image_path) -> None:
        self._sim = sim
        self._step = step
        self._pixmap = QPixmap(str(image_path)) if image_path else QPixmap()
        if self._selected not in self._regions():
            self._selected = HOTSPOT
        self._apply_zoom()
        self.update()

    def zoom(self) -> float:
        return self._zoom

    def fit(self) -> None:
        self._fit = True
        self._apply_zoom()

    def actual_size(self) -> None:
        self._fit = False
        self._zoom = 1.0
        self._apply_zoom()

    def set_zoom(self, zoom: float) -> None:
        self._fit = False
        self._zoom = min(MAX_ZOOM, max(MIN_ZOOM, zoom))
        self._apply_zoom()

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

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit:
            self._apply_zoom()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            factor = 1.1 if delta > 0 else 1 / 1.1
            self.set_zoom(self._zoom * factor)
            event.accept()
            return
        super().wheelEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#e8edf2"))
        target = self._image_rect()
        if self._pixmap.isNull() or target.isEmpty():
            painter.setPen(QColor("#5f6368"))
            painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), "Choose a screenshot for this step")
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
        mode = self._drag["mode"]
        rect = _resized(start, mode, dx, dy, self._bounds())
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

    def _apply_zoom(self) -> None:
        if self._pixmap.isNull():
            self.setMinimumSize(480, 320)
            self.zoom_changed.emit(self._zoom)
            self.update()
            return
        if self._fit:
            area = self.parentWidget().size() if isinstance(self.parentWidget(), QWidget) else self.size()
            # Fit uses the scroll viewport when the stage sits in a scroll area.
            scroll = self.parentWidget()
            while scroll is not None and not isinstance(scroll, QScrollArea):
                scroll = scroll.parentWidget()
            if isinstance(scroll, QScrollArea):
                area = scroll.viewport().size()
            width = max(1, area.width() - 16)
            height = max(1, area.height() - 16)
            self._zoom = min(width / self._pixmap.width(), height / self._pixmap.height(), MAX_ZOOM)
            self._zoom = max(MIN_ZOOM, self._zoom)
        view_w = max(480, int(self._pixmap.width() * self._zoom) + 16)
        view_h = max(320, int(self._pixmap.height() * self._zoom) + 16)
        self.setMinimumSize(view_w, view_h)
        self.resize(view_w, view_h)
        self.zoom_changed.emit(self._zoom)
        self.update()

    def _regions(self) -> dict:
        if self._sim is None or self._step is None:
            return {}
        return regions(self._sim, self._step)

    def _bounds(self) -> tuple[float, float]:
        return float(max(1, self._pixmap.width())), float(max(1, self._pixmap.height()))

    def _image_rect(self) -> QRectF:
        if self._pixmap.isNull():
            return QRectF()
        width = self._pixmap.width() * self._zoom
        height = self._pixmap.height() * self._zoom
        x = max(8.0, (self.width() - width) / 2)
        y = max(8.0, (self.height() - height) / 2)
        return QRectF(x, y, width, height)

    def _to_image(self, pos) -> tuple[float, float]:
        target = self._image_rect()
        if target.isEmpty() or self._zoom <= 0:
            return 0.0, 0.0
        return (pos.x() - target.x()) / self._zoom, (pos.y() - target.y()) / self._zoom

    def _to_view(self, region, target: QRectF) -> QRectF:
        return QRectF(
            target.x() + region.x * self._zoom,
            target.y() + region.y * self._zoom,
            region.w * self._zoom,
            region.h * self._zoom,
        )

    def _hit(self, point: tuple[float, float]):
        keys = [self._selected, *[key for key in self._regions() if key != HOTSPOT], HOTSPOT]
        seen = set()
        handle = HANDLE / max(self._zoom, 0.1)
        for key in keys:
            if key in seen or key not in self._regions():
                continue
            seen.add(key)
            region = self._regions()[key]
            corners = (
                ("nw", region.x, region.y),
                ("ne", region.x + region.w, region.y),
                ("sw", region.x, region.y + region.h),
                ("se", region.x + region.w, region.y + region.h),
            )
            for mode, cx, cy in corners:
                if abs(point[0] - cx) <= handle and abs(point[1] - cy) <= handle:
                    return key, mode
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
        fill.setAlpha(45 if key != HOTSPOT else 30)
        painter.setBrush(fill)
        painter.drawRect(box)
        painter.setBrush(color)
        for corner in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()):
            painter.drawRect(QRectF(corner.x() - 5, corner.y() - 5, 10, 10))
        if isinstance(region, (Mask, SimMask)):
            painter.setPen(QColor("#1f3b57"))
            painter.drawText(box.adjusted(6, 4, -6, -4), "Blur" if region.style == "blur" else "Pixelate")


def _resized(start: Rect, mode: str, dx: float, dy: float, bounds: tuple[float, float]) -> Rect:
    if mode == "move":
        return fit_rect(start.x + dx, start.y + dy, start.w, start.h, bounds)
    x, y, w, h = start.x, start.y, start.w, start.h
    if "w" in mode:
        x += dx
        w -= dx
    if "e" in mode:
        w += dx
    if "n" in mode:
        y += dy
        h -= dy
    if "s" in mode:
        h += dy
    return fit_rect(x, y, w, h, bounds)
