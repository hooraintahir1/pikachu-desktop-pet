"""
Desktop Pet (Pikachu)
Transparent, always-on-top pet with a simple state machine.

Put this file next to your "sprites" folder, e.g.
    D:\\Semester 5\\projects\\pet.py
    D:\\Semester 5\\projects\\sprites\\pikachu.png  (+ happy, sleepingP, nap, running.gif)

Each still picture is one pose and the code fakes the animation (breathing,
squash and stretch, floating Zzz). "running.gif" is a real animation: it is
used for every run, and the pet falls back to pikachu.png if it's missing.

States: idle, run, bounce, sleep, nap

Automatic:
    Instagram Reels open in Chrome -> run along the taskbar, and after
                                      REELS_LIMIT_SECONDS sprint up to the tab's X and close it
    Spotify playing                -> bounce
    otherwise                      -> idle

Mouse:
    Left-click + drag  -> move the pet anywhere (it stays where you drop it)
    Right-click        -> menu: auto mode on/off, pick a state yourself,
                          Reels tab closing on/off + test, reset position, quit

Problems? Look at  pikachu.log  (it is created next to this file).
"""
import math
import sys
import time
import traceback
from pathlib import Path

LOG_FILE = Path(__file__).parent / "pikachu.log"


def log(msg: str):
    """Write a line to pikachu.log (pythonw has no console, so this is how we see what happened)."""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S  ") + msg + "\n")
    except OSError:
        pass


log(f"launched: {sys.executable} {' '.join(sys.argv[1:])}")   # proves the process started at all

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageSequence
    from PyQt6.QtCore import QPointF, Qt, QTimer
    from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
    from PyQt6.QtWidgets import QApplication, QMenu, QWidget

    from media_watcher import MediaWatcher
    from reels_server import ReelsServer
except Exception:
    log("COULD NOT START: a package or file is missing, or this is the wrong Python.\n"
        f"python: {sys.executable}\n" + traceback.format_exc())
    raise

# ---------------- SETTINGS (tweak these) ----------------
SPRITES_DIR = Path(__file__).parent / "sprites"

# Which picture (file name WITHOUT the .png/.jpg/.gif) is used for which state.
# A list means "try these in order": run uses running.gif, or pikachu.png if there is no gif.
SPRITE_FILES = {
    "idle":   "pikachu",
    "run":    ["running", "pikachu"],
    "bounce": "happy",
    "sleep":  "sleepingP",
    "nap":    "nap",
}
STATES = list(SPRITE_FILES)

# how tall each pose is on screen (pixels). Lying-down poses look better smaller.
PET_SCALE = 1.0           # overall size: 1.0 = normal, 0.8 = smaller, 1.2 = bigger
_BASE_HEIGHT = {"idle": 96, "run": 96, "bounce": 96, "sleep": 70, "nap": 70}
STATE_HEIGHT = {k: round(v * PET_SCALE) for k, v in _BASE_HEIGHT.items()}

# Which apps make the pet bounce. Words that appear in the app's Windows id.
# ["spotify"] = Spotify only.  [] = ANY app playing media (YouTube, VLC, ...)
MEDIA_APPS = ["spotify"]

# ---- Reels tab closer ----
CLOSE_TABS = True          # False = Pikachu only runs around, never closes the tab
REELS_LIMIT_SECONDS = 10   # seconds of Reels before Pikachu closes the tab (0 = right away)

# Where Chrome draws its tab buttons, in screen units (measured from your 13.3" Dell at 150% scaling,
# which is a 1280x720 screen). If Pikachu lands a bit left/right/above/below the cross, nudge these:
TAB_CROSS_Y = 21           # how far below the top of the Chrome window the tab's X button is
TAB_FIRST_CROSS_X = 16     # moves ALL crosses left (smaller) or right (bigger)
TAB_MAX_PITCH = 238        # how far apart tabs are when there are only a few
TAB_STRIP_RESERVED = 392   # width Chrome keeps for the non-tab stuff (left buttons, +, Gemini, window buttons)
HEAD_GAP = 14              # how far under the cross Pikachu's head stops

# WHICH PICTURE Pikachu uses during each part of the tab hunt. Each value is one of:
#   "idle" = pikachu.png    "run" = running.gif (or pikachu.png if there is no gif)
#   "bounce" = happy.png    "sleep" = sleepingP.png    "nap" = nap.png
# To make the sprint along the taskbar use the plain idle picture instead of the gif,
# change  "approach": "run"  to  "approach": "idle".
HUNT_SPRITES = {
    "approach": "run",     # sprinting along the taskbar to the tab
    "climb":    "idle",    # jumping up to the tab strip
    "click":    "idle",    # crouch, poke the X and wait for the tab to close
    "fall":     "idle",    # dropping back down to the taskbar
}

HOME_MARGIN_X = 20        # gap from the RIGHT edge of the screen (moves it left/right over the clock)
FEET_OFFSET = 2           # how many pixels the feet sink into the taskbar (0 = just touching)
RUN_SPEED = max(2, round(6 * PET_SCALE))   # pixels per tick while wandering
HUNT_SPEED = RUN_SPEED * 3                 # pixels per tick while sprinting to the tab (~540 px/second)
CLIMB_SPEED = max(8, round(24 * PET_SCALE))  # pixels per tick going up the screen
FALL_GRAVITY = 1.6         # how fast he drops back down afterwards
BOUNCE_HEIGHT = round(30 * PET_SCALE)      # how high the bounce jumps
FACES_RIGHT = True        # set False if pikachu.png looks LEFT and runs backwards
RUN_GIF_FACES_RIGHT = True  # set False if running.gif looks LEFT and runs backwards

# Background removal (only used for pictures that are NOT already transparent)
BG_TOLERANCE = 60         # higher = removes more of the background, too high eats the pet
EDGE_TRIM = 1             # shave this many pixels off the cut-out edge (removes white halo)

TICK_MS = 33              # ~30 fps
STARTUP_DELAY_SECONDS = 8  # when Windows starts the pet at login, wait this long for the desktop + taskbar
# --------------------------------------------------------

EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
WORK_SIZE = 512           # still pictures are shrunk to this before processing (speed)
GIF_WORK_SIZE = 256       # GIF frames are shrunk to this (there are many of them)
MAX_GIF_FRAMES = 120
TOP_PAD = BOUNCE_HEIGHT + 12   # spare room above the pet (for bouncing, hops, Zzz)
GROUND = 6                # gap under the pet's feet inside its window


def find_image(stem: str):
    """Find sprites/<stem>.<any image extension>, ignoring upper/lower case."""
    if not SPRITES_DIR.is_dir():
        return None
    for f in SPRITES_DIR.iterdir():
        if f.stem.lower() == stem.lower() and f.suffix.lower() in EXTS:
            return f
    return None


def remove_background(img: Image.Image):
    """Make the background transparent by flood-filling in from the 4 corners."""
    w, h = img.size
    for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        if img.getpixel(seed)[3] != 0:
            ImageDraw.floodfill(img, seed, (0, 0, 0, 0), thresh=BG_TOLERANCE)
    if EDGE_TRIM > 0:
        r, g, b, a = img.split()
        for _ in range(EDGE_TRIM):
            a = a.filter(ImageFilter.MinFilter(3))
        img.putalpha(a)


def load_frames(path: Path, height: int):
    """
    Load a picture OR an animated GIF as a list of pixmaps plus how long each is shown (ms).
    Backgrounds are cut out if needed, and every frame is cropped/scaled the same way
    so the animation doesn't jitter.
    """
    src = Image.open(path)
    is_anim = getattr(src, "is_animated", False)
    limit = GIF_WORK_SIZE if is_anim else WORK_SIZE

    frames, durs = [], []
    for frame in ImageSequence.Iterator(src):
        d = frame.info.get("duration", 0) or 0
        durs.append(d if d >= 20 else 100)  # browsers show 0/10 ms GIF frames at 100 ms
        f = frame.convert("RGBA")
        f.thumbnail((limit, limit), Image.LANCZOS)
        if f.getchannel("A").getextrema()[0] == 255:  # no transparency yet
            remove_background(f)
        frames.append(f)
        if len(frames) >= MAX_GIF_FRAMES:
            break

    # one crop box for ALL frames (union of what's visible in each)
    box = None
    for f in frames:
        b = f.getchannel("A").getbbox()
        if b:
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]),
                                         max(box[2], b[2]), max(box[3], b[3]))
    if box:
        frames = [f.crop(box) for f in frames]

    new_w = max(1, round(frames[0].width * height / frames[0].height))
    pixmaps = []
    for f in frames:
        f = f.resize((new_w, height), Image.LANCZOS)
        data = f.tobytes("raw", "RGBA")
        qimg = QImage(data, f.width, f.height, f.width * 4, QImage.Format.Format_RGBA8888)
        pixmaps.append(QPixmap.fromImage(qimg.copy()))
    return pixmaps, durs


def placeholder(height: int):
    """Yellow circle, shown only if the idle picture can't be found."""
    pm = QPixmap(height, height)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(255, 210, 40))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(4, 4, height - 8, height - 8)
    p.setBrush(QColor(30, 30, 30))
    p.drawEllipse(height // 2 - 16, height // 2 - 10, 8, 8)
    p.drawEllipse(height // 2 + 8, height // 2 - 10, 8, 8)
    p.end()
    return pm


class Pet(QWidget):
    def __init__(self):
        super().__init__()

        try:
            if LOG_FILE.exists() and LOG_FILE.stat().st_size > 200_000:
                LOG_FILE.unlink()
        except OSError:
            pass
        log("---- Pikachu started ----")

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # no taskbar button
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # ---- load pictures (states that share a file share the loaded frames) ----
        cache = {}
        self.sprites = {}   # state -> list of pixmaps
        self.durs = {}      # state -> list of milliseconds per frame
        for state, stems in SPRITE_FILES.items():
            stems = [stems] if isinstance(stems, str) else stems
            path = next((p for p in (find_image(s) for s in stems) if p), None)
            if path is None:
                print(f"[{state}] could not find any of {stems} in {SPRITES_DIR}")
                log(f"[{state}] missing: {stems}")
                continue
            key = (path, STATE_HEIGHT[state])
            if key not in cache:
                try:
                    cache[key] = load_frames(path, STATE_HEIGHT[state])
                except Exception as e:
                    print(f"[{state}] could not load {path.name}: {e}")
                    log(f"[{state}] failed to load {path.name}: {e!r}")
                    continue
            self.sprites[state], self.durs[state] = cache[key]
            log(f"[{state}] {path.name}: {len(self.sprites[state])} frame(s)")

        if "idle" not in self.sprites:
            print("No idle picture found - showing a placeholder circle.")
            self.sprites["idle"] = [placeholder(STATE_HEIGHT["idle"])]
            self.durs["idle"] = [100]

        self.run_animated = len(self.sprites.get("run", [])) > 1

        # ---- window size: the tallest pose sits right under TOP_PAD ----
        all_w = max(pm.width() for fr in self.sprites.values() for pm in fr)
        still_w = max(pm.width() for s, fr in self.sprites.items() if s != "run" for pm in fr)
        self.ref_w = still_w + 48          # width the window had before the GIF (keeps home spot put)
        max_h = max(STATE_HEIGHT.values())
        self.base_y = TOP_PAD + max_h                      # where the feet rest in the window
        self.resize(all_w + 48, self.base_y + GROUND)

        # ---- screen limits and home spot (standing on the taskbar, above the clock) ----
        self.at_default_home = True        # False once you drag him somewhere else
        self.apply_screen()
        self.home_x = self.compute_home_x()
        self.home_y = self.ground_y
        log(f"python {sys.version.split()[0]} | screen {self.full_rect.width()}x{self.full_rect.height()}"
            f" | pet window {self.width()}x{self.height()} | home ({self.home_x:.0f}, {self.home_y})")

        # Windows is often still busy at login (taskbar not drawn yet), so re-check the screen now and then
        self.geo_timer = QTimer(self)
        self.geo_timer.timeout.connect(self.refresh_geometry)
        self.geo_timer.start(3000)

        self.x = self.home_x
        self.state = "idle"
        self.anim = "idle"
        self.facing = -1  # 1 = right, -1 = left (starts facing into the screen)
        self.tick_n = 0
        self.dragging = False
        self._grab = None

        # ---- Reels tab closer state ----
        self.close_tabs = CLOSE_TABS
        self.reels_secs = 0.0       # how long you've been on Reels
        self.reels_gone = 0.0       # how long since you left Reels
        self.mission = None         # None, "approach", "climb", "click", "fall", "land"
        self.m_tick = 0
        self.cur_y = float(self.home_y)
        self.vy = 0.0
        self.flash = 0
        self.target_x = self.target_y = 0.0
        self.cross = (0.0, 0.0)

        # ---- automatic behaviour: Reels -> run, Spotify -> bounce ----
        self.auto = True
        self.watcher = MediaWatcher(MEDIA_APPS)
        self.watcher.start()
        if not self.watcher.available:
            print("Spotify detection is OFF:", self.watcher.problem)
            log("Spotify detection is OFF: " + self.watcher.problem)
        self.server = ReelsServer()   # listens for the Chrome extension
        if self.server.started_ok:
            self.server.start()
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.auto_update)
        self.auto_timer.start(500)

        # current pose (set every tick, used when painting)
        self.sx = self.sy = 1.0
        self.rot = 0.0
        self.dy = 0.0

        self.move(int(self.x), int(self.home_y))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)

    # ---------- helpers ----------
    def apply_screen(self):
        """Read the screen size and where the taskbar is, and work out the floor."""
        screen = QApplication.primaryScreen()
        full, work = screen.geometry(), screen.availableGeometry()   # whole screen, screen minus taskbar
        self._geo_key = (full.x(), full.y(), full.width(), full.height(),
                         work.x(), work.y(), work.width(), work.height())
        self.full_rect = full
        self.left_limit = full.left()
        self.right_limit = full.right() - self.width()
        # the work area ends exactly where the taskbar starts = the "floor"
        self.ground_y = work.bottom() + 1 - self.base_y + FEET_OFFSET

    def refresh_geometry(self):
        """Taskbar appeared / resolution changed / monitor plugged in: move the pet to match."""
        screen = QApplication.primaryScreen()
        full, work = screen.geometry(), screen.availableGeometry()
        key = (full.x(), full.y(), full.width(), full.height(),
               work.x(), work.y(), work.width(), work.height())
        if key == self._geo_key:
            return
        self.apply_screen()
        if self.at_default_home:
            self.home_x = self.compute_home_x()
            self.home_y = self.ground_y
        else:
            self.home_x = min(max(self.home_x, self.left_limit), self.right_limit)
            self.home_y = min(self.home_y, self.ground_y)
        self.x = min(max(self.x, self.left_limit), self.right_limit)
        if not self.mission:
            self.cur_y = float(self.home_y)
        log(f"screen changed -> {full.width()}x{full.height()}, floor at y={self.ground_y}")

    def compute_home_x(self):
        """Resting spot above the clock. Keeps the pet's centre where it was before the wide GIF."""
        x = self.full_rect.right() - HOME_MARGIN_X - self.ref_w / 2 - self.width() / 2
        return float(min(x, self.right_limit))

    def current_pixmap(self, anim):
        """The picture to draw now (for GIFs: whichever frame the clock says)."""
        anim = anim if anim in self.sprites else "idle"
        frames, durs = self.sprites[anim], self.durs[anim]
        if len(frames) == 1:
            return frames[0]
        t = (self.tick_n * TICK_MS) % sum(durs)
        for pm, d in zip(frames, durs):
            if t < d:
                return pm
            t -= d
        return frames[-1]

    # ---------- other parts of the app call this ----------
    def set_state(self, name: str):
        if name in STATES:
            self.state = name

    def auto_update(self):
        """Called twice a second: pick the state from what's happening on the PC."""
        if not self.auto or self.mission:
            return
        if self.server.active:            # watching Instagram Reels (wins over music)
            self.set_state("run")
            self.reels_gone = 0.0
            self.reels_secs += 0.5
            if self.close_tabs and self.reels_secs >= REELS_LIMIT_SECONDS:
                self.start_mission()
        else:
            self.reels_gone += 0.5
            if self.reels_gone >= 10:     # you left Reels for a while: timer starts over
                self.reels_secs = 0.0
            if self.watcher.playing:      # Spotify playing
                self.set_state("bounce")
            else:
                self.set_state("idle")

    def manual_state(self, name: str):
        """Picked from the right-click menu: turns auto mode off."""
        self.auto = False
        self.cancel_mission()
        self.set_state(name)

    def toggle_auto(self, checked):
        self.auto = bool(checked)

    def reset_position(self):
        self.at_default_home = True
        self.home_x = self.compute_home_x()
        self.home_y = self.ground_y
        self.x = self.home_x
        self.move(int(self.x), int(self.home_y))

    # ---------- the Reels tab hunt ----------
    def toggle_close_tabs(self, checked):
        self.close_tabs = bool(checked)

    def cancel_mission(self):
        if self.mission:
            log("tab hunt cancelled")
            self.mission = None
            self.flash = 0
            self.reels_secs = 0.0
            self.cur_y = float(self.home_y)

    def tab_cross_position(self):
        """Best guess of where the Reels tab's X button is on screen (x, y)."""
        info = self.server.info
        if not info:  # extension didn't say: aim at the middle of the tab strip
            return float(self.full_rect.center().x()), float(TAB_CROSS_Y)
        if info["state"] in ("maximized", "fullscreen"):
            left, top, width = 0.0, 0.0, float(self.full_rect.width())
        else:
            left, top, width = info["left"], info["top"], info["width"]
        count = max(1, info["count"])
        pitch = min(TAB_MAX_PITCH, (width - TAB_STRIP_RESERVED) / count)
        x = left + TAB_FIRST_CROSS_X + (info["index"] + 1) * pitch
        y = top + TAB_CROSS_Y
        return x, y

    def start_mission(self):
        """Sprint to the Reels tab's X, poke it, and get the extension to close the tab."""
        if self.mission:
            return
        cx, cy = self.tab_cross_position()
        self.cross = (cx, cy)
        self.target_x = float(max(self.left_limit, min(cx - self.width() / 2, self.right_limit)))
        self.target_y = float(min(cy + HEAD_GAP - TOP_PAD, self.home_y))
        self.cur_y = float(self.home_y)
        self.vy = 0.0
        self.state = "run"
        self.mission, self.m_tick = "approach", 0
        log(f"tab hunt started: Reels tab info={self.server.info} -> X button at ({cx:.0f}, {cy:.0f})")

    def mission_step(self):
        self.m_tick += 1
        n = self.m_tick
        self.sx = self.sy = 1.0
        self.rot = 0.0
        self.dy = 0.0
        if self.flash > 0:
            self.flash -= 1

        if self.mission == "approach":              # sprint along the taskbar to the tab's x
            self.anim = HUNT_SPRITES["approach"]
            diff = self.target_x - self.x
            self.facing = 1 if diff > 0 else -1
            if abs(diff) <= HUNT_SPEED:
                self.x = self.target_x
                self.mission, self.m_tick = "climb", 0
            else:
                self.x += HUNT_SPEED * self.facing
            if not (self.anim == "run" and self.run_animated):   # a still picture needs fake hops and a lean
                self.dy = -abs(math.sin(self.tick_n * 0.45)) * 6
                self.rot = 6 * self.facing

        elif self.mission == "climb":               # jump up to the tab strip
            self.anim = HUNT_SPRITES["climb"]
            diff = self.target_y - self.cur_y
            if abs(diff) <= CLIMB_SPEED:
                self.cur_y = self.target_y
                self.mission, self.m_tick = "click", 0
            else:
                self.cur_y += CLIMB_SPEED if diff > 0 else -CLIMB_SPEED
            self.sy, self.sx = 1.10, 0.93

        elif self.mission == "click":
            self.anim = HUNT_SPRITES["click"]
            if n <= 8:                              # crouch
                k = n / 8
                self.sy, self.sx = 1 - 0.10 * k, 1 + 0.06 * k
            elif n <= 14:                           # poke the X
                self.sy, self.sx = 1.12, 0.93
                self.dy = -10
                if n == 11:
                    self.server.request_close()     # the extension closes the tab now
                    self.flash = 12
                    log("clicked the X: asked the extension to close the tab")
            elif n <= 28 or (not self.server.close_sent and n <= 150):
                # little hops, but stay put until the extension has really picked up the order
                self.dy = -abs(math.sin(n * 0.3)) * 6
            else:
                if self.server.close_sent:
                    log("the extension closed the tab")
                else:
                    log("NOTHING closed the tab: the extension never answered. "
                        "Reload it on chrome://extensions and refresh the Instagram tab.")
                self.server.clear()
                self.mission, self.m_tick, self.vy = "fall", 0, 0.0

        elif self.mission == "fall":                # drop back down to the taskbar
            self.anim = HUNT_SPRITES["fall"]
            self.vy += FALL_GRAVITY
            self.cur_y += self.vy
            self.sy, self.sx = 1.08, 0.95
            if self.cur_y >= self.home_y:
                self.cur_y = float(self.home_y)
                self.mission, self.m_tick = "land", 0

        elif self.mission == "land":                # little squash, then back to normal
            self.anim = "idle"
            k = 1 - n / 8
            self.sy, self.sx = 1 - 0.18 * k, 1 + 0.12 * k
            if n >= 8:
                self.mission = None
                self.state = "idle"
                self.reels_secs = 0.0
                log("tab hunt finished")

    # ---------- main loop ----------
    def tick(self):
        self.tick_n += 1
        t = self.tick_n

        # being dragged: stay under the mouse, look "picked up"
        if self.dragging:
            self.anim = "idle"
            self.sx, self.sy, self.rot, self.dy = 0.95, 1.06, 0.0, 0.0
            self.update()
            return

        # on a mission: sprint to the Reels tab and close it
        if self.mission:
            self.mission_step()
            self.move(int(self.x), int(self.cur_y))
            self.update()
            return

        self.anim = self.state

        # --- movement ---
        if self.state == "run":
            self.x += RUN_SPEED * self.facing
            if self.x >= self.right_limit:
                self.x = float(self.right_limit)
                self.facing = -1
            elif self.x <= self.left_limit:
                self.x = float(self.left_limit)
                self.facing = 1
        elif abs(self.x - self.home_x) > RUN_SPEED:
            # not running, but away from home: jog back first
            direction = -1 if self.x > self.home_x else 1
            self.facing = direction
            self.x += RUN_SPEED * direction
            self.anim = "run"
        else:
            self.x = self.home_x
            self.facing = -1

        # --- pose (this is where the "animation" comes from) ---
        self.sx = self.sy = 1.0
        self.rot = 0.0
        self.dy = 0.0

        if self.anim == "idle":
            s = math.sin(t * 0.09)          # slow breathing
            self.sy = 1 + 0.025 * s
            self.sx = 1 - 0.010 * s
        elif self.anim == "run":
            if not self.run_animated:       # the GIF already animates itself
                self.dy = -abs(math.sin(t * 0.45)) * 6   # little hops
                self.rot = 6 * self.facing               # lean forward
        elif self.anim == "bounce":
            h = abs(math.sin(t * 0.15))              # 0 = landed, 1 = highest point
            self.dy = -h * BOUNCE_HEIGHT             # jumps UP from the taskbar
            self.sy = 0.88 + 0.18 * h                # squash on landing, stretch in air
            self.sx = 1.12 - 0.17 * h
        elif self.anim in ("sleep", "nap"):
            s = math.sin(t * 0.05)                   # slower, deeper breathing
            self.sy = 1 + 0.03 * s
            self.sx = 1 - 0.012 * s

        self.move(int(self.x), int(self.home_y))
        self.update()

    # ---------- drawing ----------
    def paintEvent(self, _event):
        anim = self.anim if self.anim in self.sprites else "idle"
        pm = self.current_pixmap(anim)

        faces_right = RUN_GIF_FACES_RIGHT if (anim == "run" and self.run_animated) else FACES_RIGHT
        flip = (self.facing == -1) if faces_right else (self.facing == 1)
        if anim != "run" and self.mission != "approach":
            flip = False  # only the running pose (and the sprint to the tab) turns around

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # pivot = bottom-centre of the pet (its feet)
        feet_x = self.width() / 2
        feet_y = self.base_y + self.dy
        p.translate(feet_x, feet_y)
        p.rotate(self.rot)
        p.scale(-self.sx if flip else self.sx, self.sy)
        p.drawPixmap(-pm.width() // 2, -pm.height(), pm)
        p.resetTransform()

        # floating "Z z z" while deep asleep
        if self.anim == "sleep":
            font = QFont("Segoe UI", 12)
            font.setBold(True)
            p.setFont(font)
            for i in range(3):
                phase = (self.tick_n * 0.012 + i / 3) % 1.0
                p.setOpacity(1.0 - phase)
                p.setPen(QColor(90, 140, 255))
                zx = feet_x + pm.width() * 0.25 + phase * 18
                zy = self.base_y - pm.height() - phase * 28
                p.drawText(int(zx), int(zy), "Z")

        # little "click!" burst on the tab's X button
        if self.flash > 0 and self.mission:
            k = 1 - self.flash / 12
            cx = self.cross[0] - self.x
            cy = self.cross[1] - self.cur_y
            p.setOpacity(1 - k)
            p.setPen(QPen(QColor(255, 200, 0), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = 6 + 22 * k
            p.drawEllipse(QPointF(cx, cy), r, r)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                p.drawLine(QPointF(cx + dx * (r + 2), cy + dy * (r + 2)),
                           QPointF(cx + dx * (r + 10), cy + dy * (r + 10)))
        p.end()

    # ---------- dragging (left mouse button) ----------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.cancel_mission()   # grabbing him calls off the tab hunt
            self.dragging = True
            self._grab = event.globalPosition().toPoint() - self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if not self.dragging:
            return
        pos = event.globalPosition().toPoint() - self._grab
        x = max(self.left_limit, min(pos.x(), self.right_limit))
        # can go anywhere on screen; the lowest it can stand is on the taskbar
        y = max(self.full_rect.top() - TOP_PAD, min(pos.y(), self.ground_y))
        self.x = float(x)
        self.home_y = y
        self.move(x, y)
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.dragging:
            self.dragging = False
            self.at_default_home = False
            self.home_x = self.x  # new resting spot = wherever you dropped it
            event.accept()

    # ---------- right-click menu ----------
    def contextMenuEvent(self, event):
        menu = QMenu(self)
        auto = menu.addAction("Auto mode (follows your music)")
        auto.setCheckable(True)
        auto.setChecked(self.auto)
        auto.triggered.connect(self.toggle_auto)
        menu.addSeparator()
        for s in STATES:
            menu.addAction(s).triggered.connect(lambda _=False, st=s: self.manual_state(st))
        menu.addSeparator()
        close_opt = menu.addAction(f"Close Reels tab after {REELS_LIMIT_SECONDS}s")
        close_opt.setCheckable(True)
        close_opt.setChecked(self.close_tabs)
        close_opt.triggered.connect(self.toggle_close_tabs)
        test = menu.addAction("Close Reels tab now (test, needs Reels open)")
        test.setEnabled(self.server.active and not self.mission)
        test.triggered.connect(lambda _=False: self.start_mission())
        menu.addSeparator()
        menu.addAction("Reset position").triggered.connect(self.reset_position)
        menu.addAction("Quit").triggered.connect(QApplication.quit)
        menu.exec(event.globalPos())


def _crash_hook(exc_type, exc, tb):
    """Without this, one error inside the pet silently kills it. Now it's logged and the pet carries on."""
    log("ERROR (pet keeps running):\n" + "".join(traceback.format_exception(exc_type, exc, tb)))


if __name__ == "__main__":
    sys.excepthook = _crash_hook
    try:
        if "--startup" in sys.argv:   # started by Windows at login (see install_startup.py)
            log(f"started by Windows login: waiting {STARTUP_DELAY_SECONDS}s for the desktop")
            time.sleep(STARTUP_DELAY_SECONDS)
        app = QApplication(sys.argv)
        pet = Pet()
        if not pet.server.started_ok:
            # The port is taken, which almost always means Pikachu is already running.
            print(pet.server.problem)
            log("not starting: " + pet.server.problem)
            sys.exit(0)
        pet.show()
        log("window shown")
        app.aboutToQuit.connect(pet.watcher.stop)
        app.aboutToQuit.connect(pet.server.stop)
        sys.exit(app.exec())
    except SystemExit:
        raise
    except Exception:
        log("CRASHED while starting:\n" + traceback.format_exc())
        raise