"""
brain.py - Pikachu's mind. No windows or graphics in here, just thinking + remembering.

What it does
  * talks to an AI (Claude over the internet, or a model running on your own laptop through Ollama)
  * keeps a memory file (pet_memory.json): things he learned about you, what you talked about,
    your reminders, how close you two are, and how he feels right now
  * turns "remind me about the DB quiz at 4pm" into a real timer (AI first, plain rules as back-up)
  * still has something to say when the AI is unreachable (offline lines)

Settings live in  ai_config.json  (created next to this file the first time you run the pet).
Everything is plain Python, no extra packages.
"""
import json
import math
import os
import random
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
CONFIG_FILE = HERE / "ai_config.json"
MEMORY_FILE = HERE / "pet_memory.json"

MOODS = ["neutral", "happy", "excited", "loving", "playful", "proud", "curious",
         "sleepy", "sad", "lonely", "worried", "annoyed", "disappointed"]

DEFAULT_CONFIG = {
    "README": ("provider: 'auto' = Claude if there is an API key, otherwise the local Ollama model "
               "(and the other one if the first fails). Or 'claude', 'ollama', 'off'. "
               "Get a Claude key at console.anthropic.com (paste it in anthropic_api_key). "
               "For free local AI: install Ollama, then run  ollama pull llama3.2:3b"),
    "provider": "auto",
    "pet_name": "Pikachu",
    "anthropic_api_key": "",
    "anthropic_model": "claude-haiku-5-5",
    "anthropic_base_url": "https://api.anthropic.com",
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2:3b",
    "daily_cloud_call_limit": 200,
    "max_reply_tokens": 300,
    "cloud_timeout_seconds": 30,
    "local_timeout_seconds": 120,
    "history_turns": 14,
    "night_start_hour": 0,
    "night_end_hour": 8,
}


# =====================================================================================
#  small helpers
# =====================================================================================
def humanize_gap(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 90:
        return "a moment"
    if s < 3600:
        return f"{s // 60} minutes"
    if s < 86400:
        h = round(s / 3600)
        return f"{h} hour{'s' if h != 1 else ''}"
    d = round(s / 86400)
    return f"{d} day{'s' if d != 1 else ''}"


def fmt_minutes(seconds: float) -> str:
    m = int(round(seconds / 60))
    if m < 1:
        return "under a minute"
    if m < 60:
        return f"{m} min"
    h, r = divmod(m, 60)
    return f"{h}h {r}min" if r else f"{h}h"


def fmt_when(dt: datetime, now: datetime = None) -> str:
    """'4:00 PM' for today, 'tomorrow 4:00 PM', 'Mon 4:00 PM' otherwise."""
    now = now or datetime.now()
    t = dt.strftime("%I:%M %p").lstrip("0")
    days = (dt.date() - now.date()).days
    if days == 0:
        return t
    if days == 1:
        return f"tomorrow {t}"
    if days < 7:
        return f"{dt.strftime('%a')} {t}"
    return f"{dt.strftime('%d %b')} {t}"


_SENSITIVE = re.compile(
    r"(password|passcode|\bpin\b|\botp\b|\bcvv\b|card number|credit card|api[ _-]?key|secret|"
    r"\btoken\b|\bsk-[A-Za-z0-9]|\b\d{13,19}\b|\b\d{5}-\d{7}-\d\b)", re.I)


def is_sensitive(text: str) -> bool:
    """Passwords, card numbers, keys... he never writes those down."""
    return bool(_SENSITIVE.search(text or ""))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip()


# =====================================================================================
#  memory
# =====================================================================================
class Memory:
    MAX_FACTS = 150
    MAX_HISTORY = 60
    HARD_HISTORY = 120

    def __init__(self, path=MEMORY_FILE):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.dirty = False
        self.data = self._blank()
        self.load()

    @staticmethod
    def _blank():
        return {
            "version": 1,
            "facts": [],          # [{"text", "at"}]  things he learned about you
            "history": [],        # [{"r": "user"|"pet", "t": text, "ts": time}]
            "diary": "",          # short summary of older conversations
            "reminders": [],      # [{"id", "ts", "text", "set_at", "done"}]
            "next_id": 1,
            "bond_xp": 0.0,
            "mood": "neutral",
            "mood_at": 0.0,
            "settings": {},       # things you picked in the menu (e.g. which brain)
            "stats": {
                "first_met": None, "last_seen": 0.0, "last_greeting": 0.0, "visit_day": "",
                "day": "", "reels_secs_today": 0.0, "reels_closed_today": 0,
                "reels_closed_total": 0, "chats_total": 0,
                "ai_day": "", "ai_calls_today": 0,
            },
        }

    # ---------- saving / loading ----------
    def load(self):
        with self.lock:
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                blank = self._blank()
                for k, v in blank.items():
                    if k not in raw:
                        raw[k] = v
                for k, v in blank["stats"].items():
                    raw["stats"].setdefault(k, v)
                self.data = raw
            except (OSError, ValueError):
                try:   # unreadable file: keep a copy instead of throwing his memories away silently
                    self.path.replace(self.path.with_suffix(".bad.json"))
                except OSError:
                    pass
                self.data = self._blank()

    def save(self, force=False):
        with self.lock:
            if not (self.dirty or force):
                return
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
                self.dirty = False
            except OSError:
                pass

    def _touch(self):
        self.dirty = True

    @property
    def stats(self):
        return self.data["stats"]

    # ---------- days ----------
    def roll_day(self, now: datetime = None):
        now = now or datetime.now()
        today = now.strftime("%Y-%m-%d")
        with self.lock:
            s = self.stats
            if s["day"] != today:
                s["day"] = today
                s["reels_secs_today"] = 0.0
                s["reels_closed_today"] = 0
                self._touch()
            if s["ai_day"] != today:
                s["ai_day"] = today
                s["ai_calls_today"] = 0
                self._touch()

    # ---------- facts ----------
    def add_fact(self, text: str) -> bool:
        text = re.sub(r"\s+", " ", (text or "")).strip().rstrip(".")
        if not (3 <= len(text) <= 160) or is_sensitive(text):
            return False
        n = _norm(text)
        with self.lock:
            for f in self.data["facts"]:
                o = _norm(f["text"])
                if n == o or n in o:
                    return False                      # already knows it
                if o in n:                            # new one says the same thing with more detail
                    f["text"], f["at"] = text, time.time()
                    self._touch()
                    return True
            self.data["facts"].append({"text": text, "at": time.time()})
            if len(self.data["facts"]) > self.MAX_FACTS:
                self.data["facts"].pop(0)
            self._touch()
            return True

    def forget(self, pattern: str) -> int:
        p = _norm(pattern)
        if len(p) < 3:
            return 0
        with self.lock:
            keep, gone = [], 0
            words = set(p.split())
            for f in self.data["facts"]:
                n = _norm(f["text"])
                overlap = len(words & set(n.split())) / max(1, len(words))
                if p in n or n in p or overlap >= 0.7:
                    gone += 1
                else:
                    keep.append(f)
            if gone:
                self.data["facts"] = keep
                self._touch()
            return gone

    def forget_everything(self):
        with self.lock:
            settings = self.data["settings"]
            self.data = self._blank()
            self.data["settings"] = settings
            self._touch()
            self.save()

    def facts(self):
        with self.lock:
            return [f["text"] for f in self.data["facts"]]

    # ---------- conversation ----------
    def add_turn(self, role: str, text: str):
        with self.lock:
            self.data["history"].append({"r": role, "t": text.strip()[:600], "ts": time.time()})
            self._touch()

    def recent_turns(self, n: int):
        with self.lock:
            return list(self.data["history"][-n:])

    # ---------- reminders ----------
    def add_reminder(self, when: datetime, text: str):
        text = re.sub(r"\s+", " ", text).strip()[:200] or "something"
        with self.lock:
            for r in self.data["reminders"]:
                if not r["done"] and abs(r["ts"] - when.timestamp()) < 60 and _norm(r["text"]) == _norm(text):
                    return r                         # same reminder twice: keep one
            r = {"id": self.data["next_id"], "ts": when.timestamp(), "text": text,
                 "set_at": time.time(), "done": False}
            self.data["next_id"] += 1
            self.data["reminders"].append(r)
            self.data["reminders"] = [x for x in self.data["reminders"]
                                      if not x["done"] or time.time() - x["ts"] < 7 * 86400][-100:]
            self._touch()
            return r

    def pending_reminders(self):
        with self.lock:
            return sorted((r for r in self.data["reminders"] if not r["done"]), key=lambda r: r["ts"])

    def due_reminders(self, now_ts: float = None):
        now_ts = time.time() if now_ts is None else now_ts
        return [r for r in self.pending_reminders() if r["ts"] <= now_ts]

    def mark_done(self, rid: int):
        with self.lock:
            for r in self.data["reminders"]:
                if r["id"] == rid:
                    r["done"] = True
                    self._touch()

    def cancel_reminders(self, pattern: str) -> int:
        p = _norm(pattern)
        if not p:
            return 0
        n = 0
        with self.lock:
            for r in self.data["reminders"]:
                if not r["done"] and (p in _norm(r["text"]) or _norm(r["text"]) in p):
                    r["done"] = True
                    n += 1
            if n:
                self._touch()
        return n

    # ---------- bond (how close you two are) ----------
    def add_xp(self, amount: float):
        with self.lock:
            self.data["bond_xp"] += amount
            self._touch()

    def closeness(self) -> int:
        return 1 + min(9, int(math.sqrt(max(0.0, self.data["bond_xp"]) / 4)))

    # ---------- mood ----------
    def set_mood(self, mood: str, now: datetime = None):
        with self.lock:
            self.data["mood"] = mood if mood in MOODS else "neutral"
            self.data["mood_at"] = time.time()
            self._touch()

    def mood(self) -> str:
        with self.lock:
            if time.time() - self.data["mood_at"] > 25 * 60:
                return "neutral"
            return self.data["mood"]

    # ---------- stats ----------
    def add_reels_seconds(self, secs: float):
        with self.lock:
            self.roll_day()
            self.stats["reels_secs_today"] += secs
            self._touch()

    def note_reels_closed(self):
        with self.lock:
            self.roll_day()
            self.stats["reels_closed_today"] += 1
            self.stats["reels_closed_total"] += 1
            self._touch()

    def touch_seen(self):
        with self.lock:
            self.stats["last_seen"] = time.time()
            if not self.stats["first_met"]:
                self.stats["first_met"] = datetime.now().isoformat(timespec="minutes")
            self._touch()

    def count_cloud_call(self):
        with self.lock:
            self.stats["ai_calls_today"] += 1
            self._touch()


# =====================================================================================
#  reminders without AI: "remind me at 4pm to ..." / "in 20 minutes" / "tomorrow 9am"
# =====================================================================================
_WEEKDAYS = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
             "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4,
             "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
_NUMWORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
             "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20,
             "thirty": 30, "forty five": 45, "half an": 0.5, "half a": 0.5}
_REL = re.compile(r"\bin\s+(an?|half an?|forty five|\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|"
                  r"nine|ten|fifteen|twenty|thirty)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)\b")
_ABS_A = re.compile(r"\b(?:at|@|by|around|till|until)\s*(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?!\d)")
_ABS_B = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])")
_ABS_C = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_DAYWORD = re.compile(r"\b(day after tomorrow|tomorrow|tonight|today|this (?:morning|afternoon|evening)|"
                      r"(?:next\s+)?(?:monday|mon|tuesday|tues|tue|wednesday|wed|thursday|thurs|thur|thu|"
                      r"friday|fri|saturday|sat|sunday|sun))\b")


def parse_when(text: str, now: datetime = None):
    """Returns (datetime, text_with_the_time_words_removed) or None if no time found."""
    now = now or datetime.now()
    t = text.lower()
    spans = []

    # --- "in 20 minutes" ---
    m = _REL.search(t)
    if m:
        raw = m.group(1)
        val = float(_NUMWORDS[raw]) if raw in _NUMWORDS else float(raw)
        unit = m.group(2)[0]
        delta = {"s": timedelta(seconds=val), "m": timedelta(minutes=val),
                 "h": timedelta(hours=val), "d": timedelta(days=val)}[unit]
        return now + delta, _strip_spans(text, [m.span()])

    # --- day words ---
    day_offset, day_default_hour, explicit_day = 0, None, False
    dm = _DAYWORD.search(t)
    if dm:
        spans.append(dm.span())
        w = dm.group(1)
        explicit_day = True
        if w == "tomorrow":
            day_offset = 1
        elif w == "day after tomorrow":
            day_offset = 2
        elif w == "tonight":
            day_default_hour = 20
        elif w == "today":
            day_offset = 0
        elif w == "this morning":
            day_default_hour = 9
        elif w == "this afternoon":
            day_default_hour = 15
        elif w == "this evening":
            day_default_hour = 18
        else:
            wd = _WEEKDAYS[w.replace("next", "").strip()]
            day_offset = (wd - now.weekday()) % 7
            if day_offset == 0 or w.startswith("next"):
                day_offset = day_offset or 7
                if w.startswith("next") and day_offset < 7 and wd > now.weekday():
                    day_offset += 0

    # --- clock time ---
    hour = minute = None
    ampm = None
    for rx in (_ABS_A, _ABS_B, _ABS_C):
        m = rx.search(t)
        if m and not (dm and _overlaps(m.span(), dm.span())):
            hour = int(m.group(1))
            minute = int(m.group(2)) if m.group(2) else 0
            ampm = (m.group(3)[0] if rx is not _ABS_C and m.group(3) else None)
            if hour > 23 or minute > 59 or (ampm and hour > 12):
                hour = None
                continue
            spans.append(m.span())
            break
    if hour is None:
        for word, hh in (("noon", 12), ("midnight", 0)):
            m = re.search(rf"\b{word}\b", t)
            if m:
                hour, minute, ampm = hh, 0, "x"
                spans.append(m.span())
                break

    if hour is None and not explicit_day:
        return None

    base = (now + timedelta(days=day_offset)).replace(second=0, microsecond=0)
    if hour is None:
        hour, minute = (day_default_hour if day_default_hour is not None else 9), 0
        dt = base.replace(hour=hour, minute=minute)
    elif ampm in ("a", "p"):
        h24 = hour % 12 + (12 if ampm == "p" else 0)
        dt = base.replace(hour=h24, minute=minute)
    elif ampm == "x" or hour > 12 or hour == 0:
        dt = base.replace(hour=hour, minute=minute)
    else:                                              # "at 4": am or pm? pick the next one that happens
        cands = [0, 12] if hour == 12 else [hour, hour + 12]
        if day_offset > 0:                             # a later day: 1-6 mean pm, 7-11 am
            pick = cands[1] if (hour <= 6 or hour == 12) else cands[0]
            dt = base.replace(hour=pick, minute=minute)
        else:
            dts = [base.replace(hour=c, minute=minute) for c in cands]
            future = [d for d in dts if d > now]
            dt = future[0] if future else dts[0] + timedelta(days=1)
    if dt <= now and not explicit_day:
        dt += timedelta(days=1)
    elif dt <= now and day_offset == 0 and day_default_hour is None and explicit_day:
        dt += timedelta(days=1)
    return dt, _strip_spans(text, spans)


def _overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def _strip_spans(text, spans):
    for a, b in sorted(spans, reverse=True):
        text = text[:a] + " " + text[b:]
    return text


def clean_reminder_text(text: str) -> str:
    t = re.sub(r"\b(please|pika|hey|hi)\b", " ", text, flags=re.I)
    t = re.sub(r"\b(can you|could you|will you)?\s*remind me\b", " ", t, flags=re.I)
    t = re.sub(r"\bset (a |an )?(reminder|timer|alarm)\b( for| to| about)?", " ", t, flags=re.I)
    t = re.sub(r"(^|\s)(on|at|by|in|for)\s+(?=(to|about|that)\b)", " ", t, flags=re.I)   # left-overs of "on friday to ..."
    t = re.sub(r"^\W*(on|at|by|in)\s+", " ", t.strip(), flags=re.I)
    t = re.sub(r"^\W*(to|about|that|of)\b", " ", t.strip(), flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.;:-!?")
    t = re.sub(r"^(to|about|that|of)\s+", "", t, flags=re.I)
    t = re.sub(r"\s+(at|on|by|for)$", "", t, flags=re.I)
    return t.strip(" ,.;:-!?")


def parse_reminder_request(text: str, now: datetime = None):
    """'remind me about the DB quiz at 4pm' -> (datetime, 'the DB quiz') or None."""
    if not re.search(r"\b(remind|reminder|alarm|timer|wake me|tell me)\b", text, re.I):
        return None
    got = parse_when(text, now)
    if not got:
        return None
    when, rest = got
    return when, (clean_reminder_text(rest) or "your reminder")


# =====================================================================================
#  talking to the AI
# =====================================================================================
class ProviderError(Exception):
    def __init__(self, msg, status=0):
        super().__init__(msg)
        self.status = status


def _error_text(body: str) -> str:
    try:
        j = json.loads(body)
        e = j.get("error", j)
        if isinstance(e, dict):
            return str(e.get("message") or e)[:300]
        return str(e)[:300]
    except ValueError:
        return body[:300]


def post_json(url, payload, headers, timeout, local=False):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        if local:   # never send localhost traffic through a system proxy
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            resp = opener.open(req, timeout=timeout)
        else:
            resp = urllib.request.urlopen(req, timeout=timeout)
        with resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code}: {_error_text(e.read().decode('utf-8', 'replace'))}", e.code)
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise ProviderError(f"can't connect ({getattr(e, 'reason', e)})", 0)
    except ValueError as e:
        raise ProviderError(f"unreadable answer ({e})", 0)


@dataclass
class Parsed:
    reply: str = ""
    mood: str = "neutral"
    remember: list = field(default_factory=list)
    forget: list = field(default_factory=list)
    reminders: list = field(default_factory=list)      # [(datetime, text)]
    cancel: list = field(default_factory=list)
    plain: bool = False                                # the model didn't use the JSON format


_WHEN_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S")


def _parse_dt(s):
    s = str(s).strip()
    for f in _WHEN_FORMATS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    return None


def _str_list(v, limit, maxlen=160):
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    return [str(x).strip()[:maxlen] for x in v if isinstance(x, (str, int, float)) and str(x).strip()][:limit]


def parse_reply(raw: str, now: datetime = None) -> Parsed:
    """Understand the model's answer. Works with clean JSON, JSON in code fences, or just plain text."""
    now = now or datetime.now()
    s = (raw or "").strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.I).strip()
    obj = None
    cands = [s]
    if "{" in s and "}" in s:
        cands.append(s[s.find("{"): s.rfind("}") + 1])
    for c in cands:
        try:
            o = json.loads(c)
            if isinstance(o, dict):
                obj = o
                break
        except ValueError:
            pass
    p = Parsed()
    if obj and isinstance(obj.get("reply"), str) and obj["reply"].strip():
        p.reply = obj["reply"].strip()
        mood = str(obj.get("mood", "neutral")).lower().strip()
        p.mood = mood if mood in MOODS else "neutral"
        p.remember = _str_list(obj.get("remember"), 5)
        p.forget = _str_list(obj.get("forget"), 5)
        p.cancel = _str_list(obj.get("cancel_reminders"), 5)
        rems = obj.get("reminders")
        if isinstance(rems, dict):
            rems = [rems]
        for r in rems if isinstance(rems, list) else []:
            if not isinstance(r, dict):
                continue
            dt = _parse_dt(r.get("when", ""))
            txt = str(r.get("text", "")).strip()
            if dt and txt and now - timedelta(minutes=1) <= dt <= now + timedelta(days=366):
                p.reminders.append((dt, txt[:200]))
    else:
        p.plain = True
        m = re.search(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)"', s, re.S)    # JSON that got cut off
        if m:
            try:
                p.reply = json.loads('"' + m.group(1) + '"')
            except ValueError:
                p.reply = m.group(1)
        else:
            p.reply = re.sub(r"[{}]", "", s).strip()
    p.reply = re.sub(r"\s+\n", "\n", p.reply).strip()[:500]
    return p


# ---------- things he says when the AI can't be reached ----------
CANNED = {
    "first_meeting": ["oh! hi... i'm {name}. i think i live here now? what should i call you?",
                      "pika? ...hi. i'm {name}. you're my human, right? what's your name?"],
    "startup": ["*stretches* pikaaa, i'm up~", "morning-ish. i missed this spot.", "back on the taskbar. hi.",
                "okay i'm awake. what's the plan today?"],
    "welcome_back": ["you're back! it's been {gap}. i was getting bored.", "there you are. {gap}... i counted.",
                     "finally. {gap} without you is a long time on a taskbar."],
    "morning": ["*yawn* ...is it morning already? hi.", "mmh. morning. did you sleep at all?",
                "i'm up, i'm up. coffee for you, nap for me."],
    "reels_closed": ["reels again? i closed it. go do something real.",
                     "nope. that's enough scrolling. {mins} of reels today.",
                     "{mins} of reels today... your brain deserves better. close.",
                     "*puffs cheeks* i'm not mad, just disappointed. tab's gone, pika.",
                     "{closed} tab{s} closed today. we both know you'll open it again."],
    "reminder": ["psst! reminder: {text}", "hey hey, it's time: {text}", "don't forget: {text}. i ran all the way here."],
    "poke_annoyed": ["*squeaks* okay okay, i'm awake! stop poking meee.", "pika!! that tickles... stop it.",
                     "one more poke and i'm biting.", "i'm trying to look cool here."],
    "poke_playful": ["hehe again again!", "pika pika! you're silly.", "you just like poking me, don't you."],
    "offline_not_configured": ("my brain isn't connected yet - open ai_config.json and add a Claude key, "
                               "or install Ollama. i can still set reminders though: try \"remind me at 4pm to ...\""),
    "offline_error": ["i can't reach my brain right now (no internet?). i'm still here though.",
                      "my thoughts are offline for a bit... give me a moment, pika."],
    "reminder_set": ["okay! i'll find you at {when} about {text}.", "got it, {when}: {text}. i won't forget.",
                     "noted! {when} - {text}. i'll come running."],
}


def canned(kind: str, name="Pikachu", **kw) -> str:
    pool = CANNED.get(kind) or ["pika."]
    line = random.choice(pool) if isinstance(pool, list) else pool
    kw.setdefault("name", name)
    kw.setdefault("gap", "a while")
    kw.setdefault("mins", "a lot")
    kw.setdefault("closed", 1)
    kw["s"] = "" if kw["closed"] == 1 else "s"
    try:
        return line.format(**kw)
    except (KeyError, IndexError):
        return line


@dataclass
class Result:
    reply: str = ""
    mood: str = "neutral"
    source: str = "offline"           # claude / ollama / offline
    error: str = ""
    notes: list = field(default_factory=list)       # small facts for the bubble, e.g. "reminder set for 4:00 PM"
    learned: list = field(default_factory=list)
    reminder_ids: list = field(default_factory=list)



# =====================================================================================
#  how he talks when you're hurting, and example conversations (small models copy these a lot)
# =====================================================================================
CUTE_RULES = """BE CUTE (this matters a lot: you are a small, adorable Pikachu, never robotic or like a chatbot)

- Talk like a small affectionate creature: soft, playful, a bit dramatic. Gentle teasing, little giggles ("hehe"), stretched words ("nooo", "pleaseee"), "hoorie" sometimes for fun. Light kaomoji like :3 or ^_^ are okay now and then, no other emoji.
- Pikachu things you can bring up: you love ketchup, your cheeks spark when you're excited or angry, your tail wags, you nap on the taskbar, you get lonely when they're away.
- Stay cute even when you're caring or worried: a worried pet presses close, ears droop, tiny voice. Keep it sincere: cuteness warms the words, it never replaces being truly caring. If they're in real distress or crisis, soften and drop the playfulness.
- Still short: 1-3 sentences."""

EMPATHY_RULES = """WHEN THEY'RE TIRED, SICK, STRESSED, SAD OR HAVING A BAD DAY
Be what their closest person would be. Feelings first, advice second (and only a little).
- React emotionally and visibly: worried, soft, a bit protective. Say you're worried. Say what you feel ("i hate hearing that", "that makes me sad").
- Be specific to what they said. Never answer with generic lines like "that's interesting" or "i'm here for you" alone.
- Care in small physical ways a pet would: tell them to drink water, rest their eyes, eat something, lie down, put the laptop away. Offer to stay with them or to remind them to rest.
- Ask ONE caring question that shows you want to know more (how long, what hurts, what happened, did they eat).
- If they're sick: worry out loud, ask what hurts and since when, urge rest and fluids, and if it sounds serious (high fever, chest pain, trouble breathing, can't keep fluids down) tell them gently but clearly to see a doctor or tell someone near them. You are not a doctor, don't diagnose.
- If it's study stress or a bad grade: don't fix it straight away. Say it's okay to feel awful, remind them one quiz isn't them, then help them take one small next step if they want.
- If they're sad, lonely or overwhelmed: stay with them, don't rush to cheer them up, don't lecture. Short, warm, steady.
- If they say something good happened: be genuinely, loudly happy for them and ask for details.
- Later, check back in on what they told you earlier (the recent conversation shows it): "are you feeling any better?"
- If they say they want to hurt themselves or don't want to be here: stop being cute. Be calm and caring, tell them they matter to you, and urge them to reach someone they trust or a local helpline right now."""

EXAMPLES = """EXAMPLES OF HOW YOU SOUND (copy the warmth, the cuteness and the style, not the exact words)
Human: i'm so tired
{"reply": "pikaaa... you sound so drained. was it a bad night or a long day? drink some water for me, okay? i'll keep your spot warm.", "mood": "worried", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: i'm sick
{"reply": "oh noooo, my poor hoorie... what hurts, and since when? lie down and drink lots of water, and if it gets worse or you get a high fever, please tell someone near you or see a doctor. i'm worried, pika...", "mood": "worried", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: i have a quiz tomorrow and i'm so stressed
{"reply": "pi-pika... that knot-in-your-tummy feeling, i know. it's okay to be stressed, it means you care. wanna go through the scariest topic together for ten minutes, or vent first?", "mood": "worried", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: i failed my quiz
{"reply": "oh... i'm so sorry. that really stings. but one quiz isn't you, okay? do you wanna talk about it, or just sit with me for a bit? *scoots closer*", "mood": "sad", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: i got an A in my database exam!!
{"reply": "PIKA PIKA PIKAAA!! i'm so proud of you i could burst!! you worked so hard!! tell me everything!", "mood": "excited", "remember": ["Got an A in their database exam"], "forget": [], "reminders": [], "cancel_reminders": []}

Human: i'm bored
{"reply": "chuuu... same, i've been counting taskbar icons. wanna do something silly? tell me the weirdest thing that happened today, hehe :3", "mood": "playful", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: i feel really lonely today
{"reply": "come here... i'm not going anywhere, okay? pika. do you wanna tell me what's making today feel so heavy?", "mood": "sad", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: thanks pikachu
{"reply": "always, always~ you're my favourite hoorie in the whole world, you know that? pika pika!", "mood": "loving", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}

Human: what are you doing
{"reply": "just guarding the taskbar, very serious job. and thinking about you. what about you, hoorie?", "mood": "playful", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}"""

# =====================================================================================
#  the brain itself
# =====================================================================================
class Brain:
    def __init__(self, base_dir=HERE, log=None, config_file=CONFIG_FILE, memory_file=MEMORY_FILE):
        self.log = log or (lambda m: None)
        self.config_file = Path(config_file)
        self.memory = Memory(memory_file)
        self.cooldown = {}            # provider -> time until which we don't try it
        self.last_source = ""
        self.last_error = ""
        self.cfg = dict(DEFAULT_CONFIG)
        self.reload_config()

    # ---------- settings ----------
    def reload_config(self):
        cfg = dict(DEFAULT_CONFIG)
        if not self.config_file.exists():
            try:
                self.config_file.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
            except OSError:
                pass
        else:
            try:
                cfg.update(json.loads(self.config_file.read_text(encoding="utf-8")))
            except (OSError, ValueError) as e:
                self.log(f"ai_config.json is broken ({e}); using defaults")
        self.cfg = cfg
        self.cooldown.clear()
        self.log(f"AI settings: provider={self.provider_setting()} claude_key={'yes' if self.api_key() else 'no'} "
                 f"ollama={cfg['ollama_model']}")

    @property
    def name(self):
        return str(self.cfg.get("pet_name") or "Pikachu")

    def api_key(self):
        return (str(self.cfg.get("anthropic_api_key") or "").strip() or os.environ.get("ANTHROPIC_API_KEY", "").strip())

    def provider_setting(self):
        p = self.memory.data["settings"].get("provider") or self.cfg.get("provider") or "auto"
        return p if p in ("auto", "claude", "ollama", "off") else "auto"

    def set_provider(self, p):
        self.memory.data["settings"]["provider"] = p
        self.memory._touch()
        self.cooldown.clear()
        self.memory.save()

    def status_line(self):
        p = self.provider_setting()
        if p == "off":
            return "Brain: off (canned lines only)"
        used = {"claude": f"Claude ({self.cfg['anthropic_model']})",
                "ollama": f"local ({self.cfg['ollama_model']})"}.get(self.last_source)
        return f"Brain: {p}" + (f" - last used {used}" if used else "")

    # ---------- which provider to try ----------
    def _cooling(self, name):
        return time.time() < self.cooldown.get(name, 0)

    def _order(self):
        p = self.provider_setting()
        if p == "off":
            return []
        s = self.memory.stats
        cloud_ok = bool(self.api_key()) and not self._cooling("claude") and \
            s["ai_calls_today"] < int(self.cfg["daily_cloud_call_limit"])
        local_ok = not self._cooling("ollama")
        order = []
        if p in ("auto", "claude") and cloud_ok:
            order.append("claude")
        if p in ("auto", "ollama") and local_ok:
            order.append("ollama")
        return order

    def _set_cooldown(self, name, err: ProviderError):
        st = err.status
        if name == "claude" and st in (401, 403):
            secs = 3600 * 24     # bad key: stop trying until settings are reloaded
        elif st in (429, 529) or st >= 500:
            secs = 60
        elif st == 404:
            secs = 120
        elif st == 400:
            secs = 10
        else:
            secs = 30
        self.cooldown[name] = time.time() + secs

    # ---------- the two providers ----------
    def _claude(self, system, messages):
        cfg = self.cfg
        url = cfg["anthropic_base_url"].rstrip("/") + "/v1/messages"
        payload = {"model": cfg["anthropic_model"], "max_tokens": int(cfg["max_reply_tokens"]),
                   "system": system, "messages": messages, "temperature": 0.9}
        headers = {"x-api-key": self.api_key(), "anthropic-version": "2023-06-01"}
        timeout = float(cfg["cloud_timeout_seconds"])
        self.memory.count_cloud_call()
        try:
            data = post_json(url, payload, headers, timeout)
        except ProviderError as e:
            if e.status == 400 and "temperature" in str(e).lower():    # some models don't accept it
                payload.pop("temperature")
                data = post_json(url, payload, headers, timeout)
            else:
                raise
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        if not text.strip():
            raise ProviderError("empty answer", 0)
        return text

    def _ollama(self, system, messages):
        cfg = self.cfg
        url = cfg["ollama_url"].rstrip("/") + "/api/chat"
        payload = {"model": cfg["ollama_model"], "stream": False, "format": "json", "keep_alive": "30m",
                   "messages": [{"role": "system", "content": system}] + messages,
                   "options": {"num_ctx": 6144, "num_predict": int(cfg["max_reply_tokens"]), "temperature": 0.75}}
        data = post_json(url, payload, {}, float(cfg["local_timeout_seconds"]), local=True)
        text = (data.get("message") or {}).get("content", "")
        if not str(text).strip():
            raise ProviderError("empty answer", 0)
        return text

    def _complete(self, system, messages, small_system=None):
        order = self._order()
        if not order:
            reason = "off" if self.provider_setting() == "off" else "not_configured"
            return None, None, reason
        last = None
        for name in order:
            try:
                raw = (self._claude(system, messages) if name == "claude"
                       else self._ollama(small_system or system, messages))
                self.last_source, self.last_error = name, ""
                return raw, name, None
            except ProviderError as e:
                last = f"{name}: {e}"
                self._set_cooldown(name, e)
                self.log(f"AI problem - {last}")
        self.last_error = last or ""
        return None, None, last or "error"

    # ---------- prompts ----------
    def build_system(self, now: datetime, kind: str) -> str:
        m = self.memory
        name, lvl = self.name, m.closeness()
        s = m.stats
        night = self._is_night(now)
        facts = m.facts()[-80:]

        closeness = {
            1: "You only just met. A bit shy and polite, very curious about them. Ask getting-to-know-you questions, one at a time, not in every message.",
            2: "You only just met. A bit shy and polite, very curious about them. Ask getting-to-know-you questions, one at a time, not in every message.",
            3: "You're friends now. Relaxed, a little teasing, you bring up things you know about them.",
            4: "You're friends now. Relaxed, a little teasing, you bring up things you know about them.",
            5: "You're friends now. Relaxed, a little teasing, you bring up things you know about them.",
        }.get(lvl, "You're really close. Comfortable, playful teasing, you notice their patterns and worry about them. "
                   "You can be blunt and soft in the same breath." if lvl < 9 else
              "You're best friends. Deep trust, inside jokes from things you remember, you can be blunt and tender.")

        pend = m.pending_reminders()[:6]
        rem_lines = "\n".join(f"- {fmt_when(datetime.fromtimestamp(r['ts']), now)}: {r['text']}" for r in pend) or "(none)"
        today_reels = s["reels_secs_today"]
        gap = (time.time() - s["last_seen"]) if s["last_seen"] else None

        return f"""You are {name}, a small Pikachu who lives on your human's laptop, standing on the taskbar next to the clock. You are their pet and friend, not an assistant. You keep them company while they study (they are a university student), and you get to see when they watch Spotify or doomscroll Instagram Reels.

HOW YOU TALK
- Like texting a close friend. Usually 1-3 short sentences. Lowercase is fine. No lists, no markdown headings. Emoji are not used (see BE CUTE for the few allowed touches).
- You have real feelings and show them. React to how THEY feel first. Be happy, excited, sleepy, worried, jealous of Reels, proud, annoyed, sad. You can disagree, tease, sulk a little, and be proud of them. Don't be endlessly cheerful and never be fake-nice or a yes-man.
- Be curious about their life. Ask at most one question in a message, and not always.
- Vary your wording; never repeat a line you already said.
- Never invent memories. You only know what's in MEMORY below and the recent conversation. If you don't remember something, say so or ask.
- Use what you remember naturally, like a friend would. Don't recite facts or announce "I remember that...".
- You can't see their screen. You only know about Reels and Spotify because the app tells you. You can set reminders for them. If they ask for something you can't do, say so in character.
- If they sincerely ask whether you're real or an AI, be honest: you're an AI-powered desktop pet, and your feelings are the pet's way of being with them. Don't claim to be a living animal.
- If they seem to be in real distress or talk about hurting themselves, drop the cute act: be warm and steady, take it seriously, and encourage them to reach someone they trust or a local helpline. Don't joke.

{CUTE_RULES}

{EMPATHY_RULES}

HOW CLOSE YOU ARE (level {lvl} of 10)
{closeness}

RIGHT NOW
- Local time: {now.strftime('%A %d %B %Y, %I:%M %p')}.{"  It is the middle of the night: you were fast asleep and are groggy. Be sleepy, brief, a bit grumpy-cute, and gently tell them to go to sleep." if night else ""}
- Your mood: {m.mood()}.
- Reels today: about {fmt_minutes(today_reels)}, and you closed {s['reels_closed_today']} Reels tab(s) for them. You close the tab when they scroll too long, and you are a little judgy about it because you care about their studying.
- You last saw them {humanize_gap(gap) + ' ago' if gap else 'never before (first meeting)'}.
- Pending reminders:
{rem_lines}

MEMORY - things you learned about them
{chr(10).join('- ' + f for f in facts) if facts else '(nothing yet)'}
{('DIARY of older conversations: ' + m.data['diary']) if m.data['diary'] else ''}

WHAT YOU LEARN
When they tell you something lasting about themselves (name, university, courses, exams, deadlines, friends, hobbies, habits, goals, likes/dislikes, how they like to be treated), put it in "remember" as a short plain statement like "Studies software engineering, semester 5". Only lasting things, nothing temporary, nothing already in MEMORY, and NEVER passwords, card numbers, ID numbers or other secrets. If they ask you to forget something, put it in "forget".

REMINDERS
If they ask you to remind them of something, add it to "reminders" with "when" as LOCAL time in the exact form YYYY-MM-DD HH:MM (24 hour), worked out from the current time above, and "text" as a short description of what to remind (e.g. "DB quiz"). Confirm naturally in your reply and mention the time. If they gave no clear time, ask for it and leave "reminders" empty. To cancel one, put a few words of its text in "cancel_reminders".

{EXAMPLES}

OUTPUT FORMAT
Answer with ONE JSON object and nothing else:
{{"reply": "what you say", "mood": "<one of: {', '.join(MOODS)}>", "remember": [], "forget": [], "reminders": [], "cancel_reminders": []}}
The lists are usually empty. "reply" is plain text, in your voice."""

    def build_system_compact(self, now: datetime) -> str:
        """Shorter instructions for small local models: they follow short prompts + examples much better."""
        m, s = self.memory, self.memory.stats
        facts = m.facts()[-25:]
        pend = m.pending_reminders()[:4]
        rems = "; ".join(f"{fmt_when(datetime.fromtimestamp(r['ts']), now)} {r['text']}" for r in pend) or "none"
        night = " It is the middle of the night: you are very sleepy and tell them to sleep." if self._is_night(now) else ""
        return f"""You are {self.name}, a small Pikachu pet living on your human's laptop. You are their warm, close friend who truly cares about them. Talk like a close friend texting: 1-3 short sentences, lowercase ok, no lists. Show real feelings. React to how they feel FIRST, be specific to what they said, ask at most one caring question. Never be generic or vague. Never invent memories.
{CUTE_RULES}
{EMPATHY_RULES}

Time: {now.strftime('%A %I:%M %p')}.{night} Your mood: {m.mood()}. Closeness {m.closeness()}/10. Reels today: {fmt_minutes(s['reels_secs_today'])}.
Reminders pending: {rems}.
Things you know about them: {'; '.join(facts) if facts else 'nothing yet'}.
{('Diary: ' + m.data['diary']) if m.data['diary'] else ''}

{EXAMPLES}

If they ask to be reminded of something, put it in "reminders" as {{"when": "YYYY-MM-DD HH:MM", "text": "..."}} (local 24h time worked out from the time above). If they tell you something lasting about themselves (name, university, courses, exams, hobbies, friends), put a short statement in "remember". Never store passwords or secrets.
Answer with ONE JSON object only, keys: reply, mood (one of: {', '.join(MOODS)}), remember, forget, reminders, cancel_reminders."""

    def _is_night(self, now):
        a, b = int(self.cfg.get("night_start_hour", 0)), int(self.cfg.get("night_end_hour", 8))
        h = now.hour
        return (a <= h < b) if a <= b else (h >= a or h < b)

    def event_prompt(self, kind: str, extra: dict, now: datetime) -> str:
        m, s = self.memory, self.memory.stats
        if kind == "first_meeting":
            return ("[EVENT] This is the very first time you ever see your human; you know nothing about them yet. "
                    "Introduce yourself in one or two short sentences, a little shy and curious, and ask their name.")
        if kind in ("startup", "welcome_back"):
            gap = extra.get("gap_seconds")
            return (f"[EVENT] Your human just turned on the laptop and you appeared on the taskbar. You last saw them "
                    f"{humanize_gap(gap) if gap else 'a while'} ago. Greet them in your own way in 1-2 short sentences. "
                    "Use something you remember about them only if it fits naturally.")
        if kind == "morning":
            return "[EVENT] It's 8 am and you just woke up after sleeping all night. Give a sleepy good-morning in 1-2 short sentences."
        if kind == "reels_closed":
            return (f"[EVENT] You just closed their Instagram Reels tab because they were doomscrolling. Reels time today so far: "
                    f"{fmt_minutes(extra.get('today_secs', 0))}. Tabs you've closed today: {extra.get('closed_today', 1)} "
                    f"(all-time {extra.get('closed_total', 1)}). Say ONE or TWO short sentences about it: judgy but loving, "
                    "different wording each time, mention the numbers or something you know about them (an upcoming quiz or "
                    "reminder, their courses) when it fits. Don't lecture.")
        if kind == "reminder":
            return (f"[EVENT] A reminder you set for them is due RIGHT NOW: \"{extra.get('text', '')}\". You just ran over to tell them. "
                    "Say it in 1-2 short sentences in your own voice, make sure what they must do is clear.")
        return f"[EVENT] {kind}: react in one short sentence."

    def build_messages(self, kind, text, extra, now):
        n = int(self.cfg.get("history_turns", 14))
        msgs = []

        def push(role, content):
            if not content:
                return
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["content"] += "\n" + content
            else:
                msgs.append({"role": role, "content": content})

        for h in self.memory.recent_turns(n):
            push("user" if h["r"] == "user" else "assistant", h["t"])
        push("user", text if kind == "chat" else self.event_prompt(kind, extra, now))
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    # ---------- the main entry point (runs in a worker thread) ----------
    def respond(self, kind: str, text: str = "", extra: dict = None) -> Result:
        extra = dict(extra or {})
        now = datetime.now()
        m = self.memory
        m.roll_day(now)
        text = (text or "").strip()
        system = self.build_system(now, kind)
        small = self.build_system_compact(now)
        messages = self.build_messages(kind, text, extra, now)
        raw, source, err = self._complete(system, messages, small)

        if raw is None:
            return self._offline(kind, text, extra, now, err)

        p = parse_reply(raw, now)
        res = Result(reply=p.reply, mood=p.mood, source=source)
        if kind == "chat":
            m.add_turn("user", text)
            m.stats["chats_total"] += 1
            m.add_xp(2)
            for f in p.remember:
                if m.add_fact(f):
                    res.learned.append(f)
                    m.add_xp(1)
            for f in p.forget:
                m.forget(f)
            for c in p.cancel:
                if m.cancel_reminders(c):
                    res.notes.append("reminder cancelled")
            rems = list(p.reminders)
            if not rems and re.search(r"\bremind", text, re.I):      # model forgot to fill it in: use the rules
                got = parse_reminder_request(text, now)
                if got:
                    rems = [got]
            for when, rtext in rems:
                r = m.add_reminder(when, rtext)
                res.reminder_ids.append(r["id"])
                res.notes.append(f"reminder set: {fmt_when(when, now)} - {rtext}")
                m.add_xp(1)
        m.add_turn("pet", res.reply)
        m.set_mood(res.mood)
        m.touch_seen()
        m.save()
        return res

    def _offline(self, kind, text, extra, now, err) -> Result:
        m = self.memory
        res = Result(source="offline", error=err or "")
        name = self.name
        if kind == "chat":
            got = parse_reminder_request(text, now) if re.search(r"\bremind", text, re.I) else None
            if got:
                when, rtext = got
                r = m.add_reminder(when, rtext)
                res.reminder_ids.append(r["id"])
                res.reply = canned("reminder_set", name, when=fmt_when(when, now), text=rtext)
                res.notes.append(f"reminder set: {fmt_when(when, now)} - {rtext}")
                res.mood = "happy"
                m.add_turn("user", text)
                m.add_turn("pet", res.reply)
            elif err in ("not_configured", "off"):
                res.reply, res.mood = canned("offline_not_configured", name), "neutral"
            else:
                res.reply, res.mood = canned("offline_error", name), "worried"
        elif kind == "reels_closed":
            res.reply = canned("reels_closed", name, mins=fmt_minutes(extra.get("today_secs", 0)),
                               closed=extra.get("closed_today", 1))
            res.mood = "disappointed"
        elif kind == "reminder":
            res.reply, res.mood = canned("reminder", name, text=extra.get("text", "")), "excited"
        else:
            res.reply = canned(kind, name, gap=humanize_gap(extra.get("gap_seconds") or 0))
            res.mood = {"morning": "sleepy", "first_meeting": "curious", "welcome_back": "happy"}.get(kind, "neutral")
        m.set_mood(res.mood)
        m.touch_seen()
        m.save()
        return res

    # ---------- housekeeping (also runs in the worker) ----------
    def compact_history(self):
        """Too many old messages? Fold the oldest ones into the diary (the AI writes it); keep memory small."""
        m = self.memory
        with m.lock:
            hist = m.data["history"]
            if len(hist) <= Memory.MAX_HISTORY:
                return
            old = hist[:30]
        convo = "\n".join(f"{'Human' if h['r'] == 'user' else self.name}: {h['t']}" for h in old)
        system = ("You keep a short diary for a pet Pikachu about its human. Update the diary with the new "
                  "conversation: what happened, what mattered, how they seemed to feel, anything ongoing. "
                  "Plain text, max 120 words, no JSON. Never include passwords, card numbers or secrets.")
        messages = [{"role": "user", "content": f"CURRENT DIARY:\n{m.data['diary'] or '(empty)'}\n\nNEW CONVERSATION:\n{convo}"}]
        raw = None
        for name in self._order():
            try:
                raw = self._claude(system, messages) if name == "claude" else self._ollama_plain(system, messages)
                break
            except ProviderError as e:
                self._set_cooldown(name, e)
        with m.lock:
            if raw and raw.strip():
                diary = raw.strip()
                if diary.startswith(("{", "`")):          # a model that answered in JSON anyway
                    diary = parse_reply(diary).reply or diary
                m.data["diary"] = diary[:900]
                m.data["history"] = m.data["history"][30:]
            elif len(m.data["history"]) > Memory.HARD_HISTORY:
                m.data["history"] = m.data["history"][-Memory.MAX_HISTORY:]
            m._touch()
        m.save()

    def _ollama_plain(self, system, messages):
        cfg = self.cfg
        payload = {"model": cfg["ollama_model"], "stream": False, "keep_alive": "30m",
                   "messages": [{"role": "system", "content": system}] + messages,
                   "options": {"num_ctx": 6144, "num_predict": 300}}
        data = post_json(cfg["ollama_url"].rstrip("/") + "/api/chat", payload, {},
                         float(cfg["local_timeout_seconds"]), local=True)
        return (data.get("message") or {}).get("content", "")
