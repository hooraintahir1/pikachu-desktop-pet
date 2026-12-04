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
    otherwise                      -> idle; left alone 5 min -> nap; 5 more min -> sleep
    12 am - 8 am                   -> asleep, pokes don't wake him

Click him: a random noise from the "sound" folder. If he's napping/sleeping (before
12 am) a click wakes him with the pika-pika sound.

Mouse:
    Left-click + drag  -> move the pet anywhere (it stays where you drop it)
    Right-click        -> menu: auto mode on/off, pick a state yourself,
                          Reels tab closing on/off + test, reset position, quit

Problems? Look at  pikachu.log  (it is created next to this file).
"""
import math
import random
import sys
import time
import traceback
from datetime import datetime, timedelta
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
    from PyQt6.QtCore import QPointF, QRect, QUrl, Qt, QTimer
    from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
    from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox, QWidget

    from media_watcher import MediaWatcher
    from reels_server import ReelsServer
except Exception:
    log("COULD NOT START: a package or file is missing, or this is the wrong Python.\n"
        f"python: {sys.executable}\n" + traceback.format_exc())
    raise

try:   # the AI part is optional: if these files are missing or broken, the pet still works without talking
    import brain as brain_mod
    from pet_ui import AIBridge, Bubble, ChatBox, MOOD_EMOTE, draw_emote
    AI_FILES_OK = True
except Exception:
    AI_FILES_OK = False
    log("AI files (brain.py / pet_ui.py) could not load, the pet will run without talking:\n" + traceback.format_exc())

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
except Exception as e:   # sound is optional: the pet still works without it
    QAudioOutput = QMediaPlayer = None
    log(f"QtMultimedia not available, sound will use the Windows player instead: {e!r}")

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
_BASE_HEIGHT = {"idle": 96, "run": 60, "bounce": 96, "sleep": 70, "nap": 70}
STATE_HEIGHT = {k: round(v * PET_SCALE) for k, v in _BASE_HEIGHT.items()}

# Which apps make the pet bounce. Words that appear in the app's Windows id.
# ["spotify"] = Spotify only.  [] = ANY app playing media (YouTube, VLC, ...)
MEDIA_APPS = ["spotify"]

# ---- Reels tab closer ----
CLOSE_TABS = True          # False = Pikachu only runs around, never closes the tab
REELS_LIMIT_SECONDS = 10   # seconds of Reels before Pikachu closes the tab (0 = right away)

# ---- Sounds, naps and night sleep ----
SOUND_DIR = Path(__file__).parent / "sound"   # your .mp3 / .wav files live here
SOUND_VOLUME = 0.8         # 0.0 = silent ... 1.0 = full volume
WAKE_SOUND = "pika-pika"   # file name (no .mp3) played when you wake him up
NAP_AFTER_MINUTES = 5      # left alone this long while idle -> he takes a nap
SLEEP_AFTER_MINUTES = 5    # napping this much longer -> he falls asleep
NIGHT_MODE = True          # False = no night sleep at all
NIGHT_START_HOUR = 0       # 0 = 12 am. From this hour he sleeps and pokes don't wake him...
NIGHT_END_HOUR = 8         # ...until this hour (8 = 8 am). Follows your laptop's clock.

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

# ---- AI: talking, memory, reminders (settings like your API key are in ai_config.json) ----
AI_ENABLED = True          # False = no talking at all
GREET_ON_START = True      # he says hi when he appears
GREETING_COOLDOWN_MIN = 20 # but not more often than this, even if you restart him a lot
POKE_ANNOY_COUNT = 6       # this many pokes within 20 seconds and he gets cranky
REMINDER_NAG_SECONDS = 45  # reminder not dismissed? he squeaks again after this long...
REMINDER_MAX_NAGS = 3      # ...up to this many times (click his bubble to dismiss it)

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


AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".wma"}


class Sounds:
    """Plays the pet's noises. Uses Qt's player, with Windows' built-in player as a back-up."""

    def __init__(self, folder: Path, volume: float):
        self.volume = volume
        self.enabled = True
        self.players = {}
        self.files = []
        if folder.is_dir():
            self.files = sorted(f for f in folder.iterdir() if f.suffix.lower() in AUDIO_EXTS)
        log("sounds found: " + (", ".join(f.name for f in self.files) or f"NONE in {folder}"))
        self.use_mci = QMediaPlayer is None
        self.prepared = False

    def prepare(self):
        """Load the sounds into players. Done a little after start-up (or on the first click), not
        at launch, so a sleepy audio service at login can never get in the way of the pet starting."""
        if self.prepared:
            return
        self.prepared = True
        if self.use_mci:
            return
        for f in self.files:
            try:
                out = QAudioOutput()
                out.setVolume(self.volume)
                player = QMediaPlayer()
                player.setAudioOutput(out)
                player.errorOccurred.connect(lambda _err, msg, path=f: self._qt_failed(path, msg))
                player.setSource(QUrl.fromLocalFile(str(f)))
                self.players[f] = (player, out)   # keep both alive
            except Exception as e:
                log(f"could not prepare {f.name}: {e!r}")
                self.use_mci = True
        log("sounds ready")

    def _qt_failed(self, path, msg):
        log(f"Qt could not play {path.name} ({msg}): switching to the Windows player")
        self.use_mci = True
        self._play_mci(path)

    def find(self, stem: str):
        return next((f for f in self.files if f.stem.lower() == stem.lower()), None)

    def play(self, path):
        if not self.enabled or path is None:
            return
        try:
            self.prepare()
            if not self.use_mci and path in self.players:
                player, _out = self.players[path]
                player.stop()
                player.setPosition(0)
                player.play()
            else:
                self._play_mci(path)
        except Exception as e:
            log(f"sound error: {e!r}")

    def play_random(self):
        if self.files:
            self.play(random.choice(self.files))

    def play_wake(self):
        self.play(self.find(WAKE_SOUND) or (random.choice(self.files) if self.files else None))

    def _play_mci(self, path):
        """Windows' own media player (works for mp3 and wav, no packages needed)."""
        try:
            import ctypes
            mci = ctypes.windll.winmm.mciSendStringW   # only exists on Windows
            mci("close pikasound", None, 0, None)
            mci(f'open "{path}" alias pikasound', None, 0, None)
            mci(f"setaudio pikasound volume to {int(self.volume * 1000)}", None, 0, None)
            mci("play pikasound", None, 0, None)
        except Exception as e:
            log(f"Windows player failed too: {e!r}")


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
        self.state = "sleep" if self.is_night() else "idle"   # starts in bed if it's 12am-8am
        self.anim = self.state
        self.facing = -1  # 1 = right, -1 = left (starts facing into the screen)
        self.tick_n = 0
        self.dragging = False
        self._grab = None
        self.press_pos = None       # where the mouse went down (to tell a click from a drag)
        self.press_moved = False
        self.poke_until = 0         # tick number until which the little "poked" hop plays

        # ---- sounds, naps and night sleep ----
        self.sounds = Sounds(SOUND_DIR, SOUND_VOLUME)
        QTimer.singleShot(20000, self.sounds.prepare)   # so the very first click is instant
        self.last_activity = self.clock()   # last time anything happened (poke, drag, music, Reels)
        self.was_night = False

        # ---- AI: brain, bubble, chat box ----
        self.brain = self.ai = self.bubble = self.chat = None
        self.pending = {}           # request id -> what it was for
        self.pokes = []             # times of recent pokes (to notice poke-spam)
        self.emote = None           # (icon name, until tick)
        self.pose_override = None   # (sprite state, until tick) - mood shown through his picture
        self.react = None           # (name, until tick) - droop / shake / pulse
        self.visit = None           # a reminder delivery in progress
        self.mission_closed = False
        self.mission_session_secs = 0.0
        if AI_FILES_OK and AI_ENABLED:
            try:
                self.brain = brain_mod.Brain(log=log)
                self.ai = AIBridge()
                self.ai.done.connect(self.on_ai_result)
                self.bubble = Bubble()
                self.bubble.clicked.connect(self.on_bubble_clicked)
                self.chat = ChatBox(self.brain.name)
                self.chat.submitted.connect(self.send_chat)
                st = self.brain.memory.stats
                self.boot_gap = (time.time() - st["last_seen"]) if st["last_seen"] else None   # time since last run
                self.boot_first = not st["first_met"]
                self._hk = 0
                self.rem_timer = QTimer(self)
                self.rem_timer.timeout.connect(self.ai_housekeeping)
                self.rem_timer.start(1000)
                if GREET_ON_START:
                    QTimer.singleShot(6000, self.greet)
                log("AI ready: " + self.brain.status_line())
            except Exception:
                log("AI could not start, the pet will run without talking:\n" + traceback.format_exc())
                self.brain = self.ai = self.bubble = self.chat = None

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

    # ---------- clock, night time and pokes ----------
    def now(self):
        """The date and time on your laptop's clock."""
        return datetime.now()

    def clock(self):
        return time.time()

    def is_night(self):
        """True between NIGHT_START_HOUR and NIGHT_END_HOUR (12 am - 8 am)."""
        if not NIGHT_MODE:
            return False
        h = self.now().hour
        if NIGHT_START_HOUR <= NIGHT_END_HOUR:
            return NIGHT_START_HOUR <= h < NIGHT_END_HOUR
        return h >= NIGHT_START_HOUR or h < NIGHT_END_HOUR     # night that runs past midnight

    def poke(self):
        """You clicked him."""
        if self.auto and self.is_night():
            log("poked during the night: he keeps sleeping")
            return
        self.last_activity = self.clock()
        if self.auto and self.state in ("nap", "sleep"):
            log(f"poked while {self.state}: woke up")
            self.set_state("idle")
            self.sounds.play_wake()
        else:
            self.sounds.play_random()
        self.poke_until = self.tick_n + 12

        # poke-spam: he gets cranky (or playful, if you two are close)
        now = self.clock()
        self.pokes = [t for t in self.pokes if now - t < 20] + [now]
        if self.brain and len(self.pokes) >= POKE_ANNOY_COUNT and not (self.bubble and self.bubble.isVisible()):
            self.pokes = []
            playful = self.brain.memory.closeness() >= 6
            mood = "playful" if playful else "annoyed"
            self.brain.memory.set_mood(mood)
            self.apply_mood(mood)
            self.say(brain_mod.canned("poke_playful" if playful else "poke_annoyed", self.brain.name))

    def toggle_sound(self, checked):
        self.sounds.enabled = bool(checked)

    # ---------- AI: talking, feelings, reminders ----------
    def set_emote(self, kind, ticks=150):
        self.emote = (kind, self.tick_n + ticks) if kind else None

    def apply_mood(self, mood: str):
        """Show a feeling: an icon over his head, a pose, a little body language."""
        self.set_emote(MOOD_EMOTE.get(mood), 150)
        t = self.tick_n
        self.pose_override = None
        self.react = None
        if mood in ("excited", "proud", "playful", "happy"):
            self.pose_override = ("bounce", t + (90 if mood != "happy" else 45))
        elif mood == "sleepy":
            self.pose_override = ("nap", t + 150)
        if mood in ("sad", "lonely", "disappointed", "worried"):
            self.react = ("droop", t + 150)
        elif mood == "annoyed":
            self.react = ("shake", t + 45)
        elif mood in ("loving", "happy"):
            self.react = ("pulse", t + 100)

    def say(self, text, note="", sticky=False):
        if self.bubble:
            self.bubble.say(text, note=note, sticky=sticky)

    def follow_bubble(self):
        if self.bubble and self.bubble.isVisible():
            p = self.pos()
            self.bubble.follow(p.x() + self.width() / 2, p.y() + self.base_y - STATE_HEIGHT["idle"] - 6)

    def info_box(self, title, text):
        box = QMessageBox()
        box.setWindowTitle(title)
        box.setText(text)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        box.exec()

    def open_chat(self):
        if not self.brain:
            self.info_box("Pikachu", "Talking is switched off: brain.py / pet_ui.py didn't load. See pikachu.log.")
            return
        self.chat.open_near(self.frameGeometry())

    def send_chat(self, text):
        self.last_activity = self.clock()
        if self.auto and self.state in ("nap", "sleep") and not self.is_night():
            self.set_state("idle")
        self.bubble.dismiss()
        self.set_emote("dots", 60 * 30)            # "thinking..." until the answer arrives
        self.pending[self.ai.submit(self.brain.respond, "chat", text)] = "chat"

    def ask_brain(self, kind, extra=None):
        """An event (greeting, Reels closed...) he should react to in his own words."""
        if self.brain:
            self.pending[self.ai.submit(self.brain.respond, kind, "", extra or {})] = kind

    def greet(self, kind=None):
        if not self.brain or self.is_night() or self.visit:
            return
        mem = self.brain.memory
        now = time.time()
        if kind is None:
            if now - mem.stats["last_greeting"] < GREETING_COOLDOWN_MIN * 60:
                return
            gap = self.boot_gap
            if self.boot_first:
                kind = "first_meeting"
            elif gap is None or gap > 8 * 3600:
                kind = "welcome_back"
            else:
                kind = "startup"
        mem.stats["last_greeting"] = now
        gap = getattr(self, "boot_gap", None)
        self.ask_brain(kind, {"gap_seconds": gap})

    def on_ai_result(self, rid, res, err):
        kind = self.pending.pop(rid, "?")
        if res is None:
            log(f"AI worker error: {err}")
            res = brain_mod.Result(reply=brain_mod.canned("offline_error"), mood="worried", source="offline")
        if kind == "compact":
            return
        if res.error and res.source == "offline":
            log(f"AI offline for '{kind}': {res.error}")
        if kind == "reminder":
            v = self.visit
            if v and v["rid"] == rid:
                v["text"], v["mood"] = res.reply, res.mood
            return
        if self.emote and self.emote[0] == "dots":
            self.emote = None                       # stop the thinking dots
        self.apply_mood(res.mood)
        note = " | ".join(res.notes)
        self.say(res.reply, note=note)
        if res.mood in ("excited", "loving", "happy", "playful") and random.random() < 0.3:
            self.sounds.play_random()
        if kind == "chat" and len(self.brain.memory.data["history"]) > brain_mod.Memory.MAX_HISTORY:
            self.pending[self.ai.submit(self.brain.compact_history)] = "compact"

    def on_bubble_clicked(self):
        v = self.visit
        if v and v["phase"] == "talk":
            v["phase"] = "return"
            self.bubble.dismiss()

    def on_reels_closed(self):
        if not self.brain:
            return
        mem = self.brain.memory
        mem.note_reels_closed()
        s = mem.stats
        self.ask_brain("reels_closed", {"today_secs": s["reels_secs_today"], "closed_today": s["reels_closed_today"],
                                        "closed_total": s["reels_closed_total"], "session_secs": self.mission_session_secs})

    def ai_housekeeping(self):
        """Every second: save memory now and then, and notice reminders that are due."""
        if not self.brain:
            return
        self._hk += 1
        mem = self.brain.memory
        if self._hk % 30 == 0:
            mem.touch_seen()
            mem.save()
        if self.visit or self.mission or (self.dragging and self.press_moved):
            return
        due = mem.due_reminders()
        if due:
            self.start_visit(due[0])

    def start_visit(self, r):
        """A reminder is due: run to the middle of the screen, squeak and pop a bubble."""
        mem = self.brain.memory
        mem.mark_done(r["id"])
        mem.save()
        self.bubble.dismiss()
        self.chat.hide()
        self.visit = {"r": r, "phase": "go", "n": 0, "text": None, "mood": "excited", "shown": False,
                      "shown_n": 0, "nags": 0, "rid": None}
        self.visit["rid"] = self.ai.submit(self.brain.respond, "reminder", "", {"text": r["text"]})
        self.pending[self.visit["rid"]] = "reminder"
        self.last_activity = self.clock()
        if self.state in ("nap", "sleep"):
            self.state = "idle"
        log(f"reminder due: {r['text']!r}: running over")

    def visit_step(self):
        v = self.visit
        v["n"] += 1
        n = v["n"]
        self.sx = self.sy = 1.0
        self.rot = self.dy = 0.0
        if v["phase"] == "go":
            self.anim = "run"
            tx = float(max(self.left_limit, min(self.full_rect.center().x() - self.width() / 2, self.right_limit)))
            diff = tx - self.x
            step = RUN_SPEED * 2
            if abs(diff) <= step:
                self.x = tx
                v["phase"], v["n"] = "talk", 0
                self.facing = -1
                self.sounds.play_wake()
            else:
                self.facing = 1 if diff > 0 else -1
                self.x += step * self.facing
            if not self.run_animated:
                self.dy = -abs(math.sin(self.tick_n * 0.45)) * 6
                self.rot = 6 * self.facing
        elif v["phase"] == "talk":
            self.anim = "idle"
            self.dy = -abs(math.sin(n * 0.22)) * 8
            if not v["shown"] and (v["text"] is not None or n > 4 * 30):
                text = v["text"] or brain_mod.canned("reminder", self.brain.name, text=v["r"]["text"])
                self.bubble.say(text, note="reminder - click me to dismiss", sticky=True)
                self.apply_mood(v["mood"])
                v["shown"], v["shown_n"] = True, n
            if v["shown"]:
                k = n - v["shown_n"]
                per = max(1, int(REMINDER_NAG_SECONDS * 1000 / TICK_MS))
                if k > 0 and k % per == 0:
                    v["nags"] += 1
                    if v["nags"] > REMINDER_MAX_NAGS:
                        v["phase"] = "return"
                        self.bubble.dismiss()
                    else:
                        self.sounds.play_wake()
                        self.poke_until = self.tick_n + 12
        else:                                                  # return: back to his spot
            self.anim = "run"
            diff = self.home_x - self.x
            if abs(diff) <= RUN_SPEED * 2:
                self.x = self.home_x
                self.visit = None
                self.state = "idle"
                self.anim = "idle"
                self.last_activity = self.clock()
                log("reminder delivered")
            else:
                self.facing = 1 if diff > 0 else -1
                self.x += RUN_SPEED * 2 * self.facing
                if not self.run_animated:
                    self.dy = -abs(math.sin(self.tick_n * 0.45)) * 6
                    self.rot = 6 * self.facing

    # ----- menu helpers -----
    def set_brain_mode(self, mode):
        self.brain.set_provider(mode)
        self.say({"auto": "okay, thinking however i can.", "claude": "using my cloud brain only.",
                  "ollama": "using my local brain only.", "off": "brain off. i'll just squeak."}[mode])

    def reload_ai_settings(self):
        self.brain.reload_config()
        self.say("reloaded my settings.")

    def show_memories(self):
        facts = self.brain.memory.facts()
        mem = self.brain.memory
        text = (f"Closeness: {mem.closeness()}/10\n\nWhat {self.brain.name} remembers about you:\n"
                + ("\n".join("- " + f for f in facts) if facts else "(nothing yet, talk to him!)"))
        rems = mem.pending_reminders()
        if rems:
            text += "\n\nReminders:\n" + "\n".join(
                f"- {brain_mod.fmt_when(datetime.fromtimestamp(r['ts']))}: {r['text']}" for r in rems)
        text += f"\n\n(All of this lives in {brain_mod.MEMORY_FILE.name} next to pet.py. You can open or delete it any time.)"
        self.info_box("Memory", text)

    def forget_everything(self):
        box = QMessageBox()
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        box.setWindowTitle("Forget everything?")
        box.setText(f"{self.brain.name} will forget everything he learned about you, your chats, and your reminders.")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.brain.memory.forget_everything()
            self.say("...pika? who are you again? (just kidding... or am i)")

    def test_reminder(self):
        self.brain.memory.add_reminder(datetime.now() + timedelta(seconds=10), "this is a test reminder")
        self.say("okay, i'll come find you in 10 seconds.")

    def auto_update(self):
        """Called twice a second: pick the state from the time of day, Reels, music and pokes."""
        if not self.auto or self.mission or self.visit:
            return
        now = self.clock()

        # ---- night (12 am - 8 am): asleep, and nothing wakes him ----
        if self.is_night():
            if not self.was_night:
                log("night time: going to sleep until morning")
            self.was_night = True
            self.set_state("sleep")
            return
        if self.was_night:                # 8 am: the night is over, wake up quietly
            self.was_night = False
            self.last_activity = now
            self.set_state("idle")
            log("morning: woke up")
            if self.brain:
                self.greet("morning")

        if self.server.active:            # watching Instagram Reels (wins over music)
            if self.brain:
                self.brain.memory.add_reels_seconds(0.5)
            self.set_state("run")
            self.last_activity = now
            self.reels_gone = 0.0
            self.reels_secs += 0.5
            if self.close_tabs and self.reels_secs >= REELS_LIMIT_SECONDS:
                self.start_mission()
        else:
            self.reels_gone += 0.5
            if self.reels_gone >= 10:     # you left Reels for a while: timer starts over
                self.reels_secs = 0.0
            if self.watcher.playing:      # Spotify playing
                self.last_activity = now
                self.set_state("bounce")
            else:                         # nothing going on: how long has he been left alone?
                quiet = now - self.last_activity
                if quiet >= (NAP_AFTER_MINUTES + SLEEP_AFTER_MINUTES) * 60:
                    target = "sleep"
                elif quiet >= NAP_AFTER_MINUTES * 60:
                    target = "nap"
                else:
                    target = "idle"
                if target in ("nap", "sleep") and target != self.state:
                    log(f"left alone for {quiet / 60:.1f} min: {target}")
                self.set_state(target)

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
        if self.mission or self.visit:
            return
        self.mission_closed = False
        self.mission_session_secs = self.reels_secs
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
                    self.on_reels_closed()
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
        try:
            self._tick()
        finally:
            self.follow_bubble()

    def _tick(self):
        self.tick_n += 1
        t = self.tick_n

        # being dragged (not just clicked): stay under the mouse, look "picked up"
        if self.dragging and self.press_moved:
            self.anim = "idle"
            self.sx, self.sy, self.rot, self.dy = 0.95, 1.06, 0.0, 0.0
            self.update()
            return

        # delivering a reminder: run to the middle of the screen, talk, go home
        if self.visit:
            self.visit_step()
            self.move(int(self.x), int(self.home_y))
            self.update()
            return

        # on a mission: sprint to the Reels tab and close it
        if self.mission:
            self.mission_step()
            self.move(int(self.x), int(self.cur_y))
            self.update()
            return

        self.anim = self.state
        if self.pose_override and t < self.pose_override[1] and self.state == "idle":
            self.anim = self.pose_override[0]          # feeling shown through his picture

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
            if t < self.poke_until:         # just poked: a little hop
                k = math.sin((self.poke_until - t) / 12 * math.pi)
                self.dy = -k * 10
                self.sy += 0.08 * k
                self.sx -= 0.05 * k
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

        # body language for feelings
        if self.react and t < self.react[1]:
            kind = self.react[0]
            if kind == "droop":
                self.sy *= 0.95
                self.sx *= 1.02
                self.rot = -2.5
            elif kind == "shake":
                self.rot = math.sin(t * 1.6) * 5
            elif kind == "pulse":
                self.sy += 0.04 * math.sin(t * 0.3)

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

        # feeling icon over his head
        if self.emote and self.tick_n < self.emote[1]:
            top = feet_y - pm.height() * self.sy
            draw_emote(p, self.emote[0], feet_x + pm.width() * 0.3, max(12.0, top - 12), 16, self.tick_n)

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
            self.press_pos = event.globalPosition().toPoint()
            self.press_moved = False
            self._grab = self.press_pos - self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if not self.dragging:
            return
        here = event.globalPosition().toPoint()
        if not self.press_moved:
            if (here - self.press_pos).manhattanLength() < 6:
                return                        # still just a click: don't nudge him
            self.press_moved = True
        pos = here - self._grab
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
            if self.press_moved:              # you dragged him
                self.at_default_home = False
                self.home_x = self.x          # new resting spot = wherever you dropped it
                self.last_activity = self.clock()   # moving him counts as touching him
            else:                             # you just clicked him
                self.poke()
            self.press_moved = False
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_chat()
            event.accept()

    # ---------- right-click menu ----------
    def contextMenuEvent(self, event):
        menu = QMenu(self)
        if self.brain:
            m = self.brain.memory
            menu.addAction(f"Talk to {self.brain.name}...  (or double-click him)").triggered.connect(self.open_chat)
            info = menu.addAction(f"Closeness {m.closeness()}/10  |  knows {len(m.facts())} things about you")
            info.setEnabled(False)
            sub = menu.addMenu("Brain")
            sub.addAction(self.brain.status_line()).setEnabled(False)
            for mode, label in (("auto", "Auto (Claude, else local)"), ("claude", "Claude only (cloud)"),
                                ("ollama", "Local model only (Ollama)"), ("off", "Off")):
                a = sub.addAction(label)
                a.setCheckable(True)
                a.setChecked(self.brain.provider_setting() == mode)
                a.triggered.connect(lambda _=False, md=mode: self.set_brain_mode(md))
            sub.addSeparator()
            sub.addAction("Reload ai_config.json").triggered.connect(self.reload_ai_settings)
            memsub = menu.addMenu("Memory")
            memsub.addAction("What does he remember about me?").triggered.connect(self.show_memories)
            memsub.addAction("Test reminder in 10 seconds").triggered.connect(self.test_reminder)
            memsub.addAction("Forget everything...").triggered.connect(self.forget_everything)
            menu.addSeparator()
        auto = menu.addAction("Auto mode (music, Reels, naps, night sleep)")
        auto.setCheckable(True)
        auto.setChecked(self.auto)
        auto.triggered.connect(self.toggle_auto)
        snd = menu.addAction("Sound")
        snd.setCheckable(True)
        snd.setChecked(self.sounds.enabled)
        snd.triggered.connect(self.toggle_sound)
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
        if pet.brain:
            app.aboutToQuit.connect(lambda: pet.brain.memory.save(force=True))
            app.aboutToQuit.connect(pet.ai.shutdown)
        sys.exit(app.exec())
    except SystemExit:
        raise
    except Exception:
        log("CRASHED while starting:\n" + traceback.format_exc())
        raise
