"""
pet_ui.py - the little windows around Pikachu: speech bubble, chat box, mood icons,
and the helper that lets the AI think in the background without freezing the pet.
"""
import math
from concurrent.futures import ThreadPoolExecutor

from PyQt6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QApplication, QLineEdit, QWidget, QVBoxLayout


# ---------------------------------------------------------------------------------
#  AI in the background: the pet never waits for the internet
# ---------------------------------------------------------------------------------
class AIBridge(QObject):
    """submit(fn, *args) runs fn in a worker thread; `done(request_id, result, error_text)` fires back on the GUI thread."""
    done = pyqtSignal(int, object, str)

    def __init__(self):
        super().__init__()
        self.pool = ThreadPoolExecutor(max_workers=1)   # one at a time keeps the replies in order
        self._n = 0

    def submit(self, fn, *args):
        self._n += 1
        rid = self._n

        def finished(fut, rid=rid):
            try:
                self.done.emit(rid, fut.result(), "")
            except Exception as e:                      # never let a worker error kill the pet
                self.done.emit(rid, None, repr(e))

        self.pool.submit(fn, *args).add_done_callback(finished)
        return rid

    def shutdown(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


# ---------------------------------------------------------------------------------
#  mood icons floating above his head
# ---------------------------------------------------------------------------------
MOOD_EMOTE = {"loving": "heart", "happy": "heart", "excited": "bolt", "playful": "bolt",
              "proud": "bolt", "curious": "question", "sad": "drop", "lonely": "drop",
              "worried": "drop", "annoyed": "anger", "disappointed": "dots"}


def draw_emote(p: QPainter, kind: str, cx: float, cy: float, size: float, t: int):
    """Draws a small icon centred at (cx, cy). t = tick counter, used for a gentle pulse."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    k = 1 + 0.12 * math.sin(t * 0.25)
    p.translate(cx, cy)
    p.scale(k, k)
    r = size / 2
    if kind == "heart":
        path = QPainterPath()
        path.moveTo(0, r * 0.9)
        path.cubicTo(-r * 1.6, -r * 0.1, -r * 0.6, -r * 1.3, 0, -r * 0.35)
        path.cubicTo(r * 0.6, -r * 1.3, r * 1.6, -r * 0.1, 0, r * 0.9)
        p.setPen(QPen(QColor(190, 30, 70), 1.2))
        p.setBrush(QColor(255, 80, 120))
        p.drawPath(path)
    elif kind == "bolt":
        pts = QPolygonF([QPointF(r * 0.2, -r), QPointF(-r * 0.7, r * 0.15), QPointF(-r * 0.05, r * 0.15),
                         QPointF(-r * 0.3, r), QPointF(r * 0.75, -r * 0.2), QPointF(r * 0.1, -r * 0.2)])
        p.setPen(QPen(QColor(200, 140, 0), 1.2))
        p.setBrush(QColor(255, 220, 40))
        p.drawPolygon(pts)
    elif kind == "drop":
        path = QPainterPath()
        path.moveTo(0, -r)
        path.cubicTo(r * 0.9, -r * 0.1, r * 0.8, r * 0.9, 0, r * 0.9)
        path.cubicTo(-r * 0.8, r * 0.9, -r * 0.9, -r * 0.1, 0, -r)
        p.setPen(QPen(QColor(40, 110, 200), 1.2))
        p.setBrush(QColor(110, 180, 255))
        p.drawPath(path)
    elif kind == "anger":
        p.setPen(QPen(QColor(220, 40, 40), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for sx, sy in ((-1, -1), (1, 1)):
            p.drawLine(QPointF(sx * r * 0.25, sy * r * 0.9), QPointF(sx * r * 0.25, sy * r * 0.25))
            p.drawLine(QPointF(sx * r * 0.9, sy * r * 0.25), QPointF(sx * r * 0.25, sy * r * 0.25))
        for sx, sy in ((1, -1), (-1, 1)):
            p.drawLine(QPointF(sx * r * 0.25, sy * r * 0.9), QPointF(sx * r * 0.25, sy * r * 0.25))
            p.drawLine(QPointF(sx * r * 0.9, sy * r * 0.25), QPointF(sx * r * 0.25, sy * r * 0.25))
    elif kind in ("question", "exclaim"):
        f = QFont("Segoe UI", max(8, int(size * 0.9)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(60, 90, 200) if kind == "question" else QColor(220, 40, 40))
        p.drawText(QRectF(-r * 1.2, -r * 1.2, r * 2.4, r * 2.4), Qt.AlignmentFlag.AlignCenter,
                   "?" if kind == "question" else "!")
    elif kind == "dots":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(90, 90, 100))
        for i in range(3):
            lift = abs(math.sin(t * 0.18 - i * 0.7)) * r * 0.5
            p.drawEllipse(QPointF((i - 1) * r * 0.75, r * 0.3 - lift), r * 0.22, r * 0.22)
    p.restore()


# ---------------------------------------------------------------------------------
#  speech bubble
# ---------------------------------------------------------------------------------
def wrap_lines(text: str, fm: QFontMetrics, max_w: int):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            trial = (cur + " " + word) if cur else word
            if fm.horizontalAdvance(trial) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


class Bubble(QWidget):
    """A speech bubble that sits above the pet. Types the words out, then fades away (unless sticky)."""
    clicked = pyqtSignal()

    PAD = 10
    TAIL = 10
    MAX_W = 240

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.font_main = QFont("Segoe UI", 10)
        self.font_note = QFont("Segoe UI", 8)
        self.font_note.setItalic(True)
        self.lines, self.note_lines = [], []
        self.total_chars = 0
        self.shown = 0
        self.sticky = False
        self.below = False          # tail points up (bubble under the pet) when there's no room above
        self.tail_x = 0
        self.anchor = None          # (x, y_top_of_pet) in screen coordinates
        self._hide_after = 0.0
        self._typing = QTimer(self)
        self._typing.timeout.connect(self._type_more)
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(self.hide)
        self.hide()

    # ----- API -----
    def say(self, text: str, note: str = "", sticky: bool = False, seconds: float = None):
        self._hide.stop()
        self.sticky = sticky
        fm = QFontMetrics(self.font_main)
        self.lines = wrap_lines(text.strip(), fm, self.MAX_W)
        fmn = QFontMetrics(self.font_note)
        self.note_lines = wrap_lines(note.strip(), fmn, self.MAX_W) if note else []
        self.total_chars = sum(len(l) for l in self.lines)
        self.shown = 0
        w = max([fm.horizontalAdvance(l) for l in self.lines] +
                [fmn.horizontalAdvance(l) for l in self.note_lines] + [30]) + 2 * self.PAD
        h = len(self.lines) * fm.lineSpacing() + len(self.note_lines) * fmn.lineSpacing() \
            + 2 * self.PAD + (4 if self.note_lines else 0)
        self._body = (w, h)
        self.resize(w, h + self.TAIL)
        self._hide_after = seconds if seconds is not None else max(4.5, 2.5 + len(text) * 0.06)
        self._place()
        self.show()
        self.raise_()
        self._typing.start(28)
        self.update()

    def say_now(self, text, **kw):
        """Same as say() but no typing effect."""
        self.say(text, **kw)
        self.shown = self.total_chars
        self._typing.stop()
        self._after_typed()

    def dismiss(self):
        self._typing.stop()
        self._hide.stop()
        self.sticky = False
        self.hide()

    def is_talking(self):
        return self.isVisible()

    def follow(self, x: float, y_top: float):
        """Called every tick: x = centre of the pet, y_top = top of his head (screen coordinates)."""
        self.anchor = (x, y_top)
        if self.isVisible():
            self._place()

    # ----- internals -----
    def _type_more(self):
        self.shown += 2
        if self.shown >= self.total_chars:
            self.shown = self.total_chars
            self._typing.stop()
            self._after_typed()
        self.update()

    def _after_typed(self):
        if not self.sticky:
            self._hide.start(int(self._hide_after * 1000))

    def _place(self):
        if not self.anchor:
            return
        ax, ay = self.anchor
        screen = QApplication.primaryScreen().geometry()
        w, h = self.width(), self.height()
        x = int(ax - w / 2)
        x = max(screen.left() + 4, min(x, screen.right() - w - 4))
        self.tail_x = int(max(16, min(ax - x, w - 16)))
        self.below = ay - h - 2 < screen.top()
        y = int(ay + 90) if self.below else int(ay - h - 2)     # 90 ~ pet height when drawn under him
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)
        self.update()

    def mousePressEvent(self, event):
        self.clicked.emit()
        if not self.sticky:
            self.dismiss()
        event.accept()

    def paintEvent(self, _e):
        w, h = self._body
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = self.TAIL if self.below else 0
        body = QRectF(1, top + 1, w - 2, h - 2)
        path = QPainterPath()
        path.addRoundedRect(body, 12, 12)
        tail = QPainterPath()
        tx = self.tail_x
        if self.below:
            tail.moveTo(tx - 7, top + 1)
            tail.lineTo(tx, 1)
            tail.lineTo(tx + 7, top + 1)
        else:
            tail.moveTo(tx - 7, h - 1)
            tail.lineTo(tx, h + self.TAIL - 1)
            tail.lineTo(tx + 7, h - 1)
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(QPen(QColor(70, 60, 30), 1.4))
        p.setBrush(QColor(255, 252, 235))
        p.drawPath(path)

        # text, revealed a couple of letters at a time
        p.setPen(QColor(40, 36, 20))
        p.setFont(self.font_main)
        fm = QFontMetrics(self.font_main)
        y = top + self.PAD + fm.ascent()
        left = self.shown
        for line in self.lines:
            part = line[:max(0, left)]
            p.drawText(self.PAD, y, part)
            left -= len(line)
            y += fm.lineSpacing()
        if self.note_lines and self.shown >= self.total_chars:
            p.setPen(QColor(120, 100, 40))
            p.setFont(self.font_note)
            fmn = QFontMetrics(self.font_note)
            y += 4 - fm.lineSpacing() + fm.ascent() - fmn.ascent() + fmn.ascent()
            for line in self.note_lines:
                p.drawText(self.PAD, y, line)
                y += fmn.lineSpacing()
        p.end()


# ---------------------------------------------------------------------------------
#  chat box
# ---------------------------------------------------------------------------------
class ChatBox(QWidget):
    submitted = pyqtSignal(str)

    def __init__(self, name="Pikachu"):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(f"say something to {name}...  (Enter = send, Esc = close)")
        self.edit.setMaxLength(500)
        self.edit.setStyleSheet(
            "QLineEdit{background:#fffcec;border:2px solid #46401e;border-radius:12px;"
            "padding:8px 12px;font:11pt 'Segoe UI';color:#28240f;}")
        self.edit.returnPressed.connect(self._send)
        lay.addWidget(self.edit)
        self.resize(340, 56)
        self.hide()

    def _send(self):
        text = self.edit.text().strip()
        if text:
            self.edit.clear()
            self.submitted.emit(text)
        self.hide()

    def open_near(self, pet_rect: QRect):
        screen = QApplication.primaryScreen().geometry()
        x = pet_rect.left() - self.width() - 4
        if x < screen.left() + 4:
            x = pet_rect.right() + 4
        x = max(screen.left() + 4, min(x, screen.right() - self.width() - 4))
        y = min(pet_rect.bottom() - self.height() - 4, screen.bottom() - self.height() - 4)
        self.move(x, max(screen.top() + 4, y))
        self.show()
        self.raise_()
        self.activateWindow()
        self.edit.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)

    def changeEvent(self, e):
        # clicked somewhere else with nothing typed: tuck the box away
        from PyQt6.QtCore import QEvent
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow() and not self.edit.text().strip():
            QTimer.singleShot(150, lambda: (not self.isActiveWindow()) and self.hide())
        super().changeEvent(e)
