"""
Media watcher - tells the pet whether Spotify (or any app) is playing music.

It asks Windows' "media session" system (the thing behind the volume pop-up
that shows the song name) which apps are playing. A small background thread
checks once a second and keeps a True/False in  watcher.playing

Test it on its own (play/pause Spotify and watch the output):
    python media_watcher.py
"""
import asyncio
import threading

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    )
    _IMPORT_ERROR = None
except Exception as e:  # not on Windows, or packages not installed
    MediaManager = PlaybackStatus = None
    _IMPORT_ERROR = e


class MediaWatcher(threading.Thread):
    def __init__(self, app_keywords=("spotify",), poll_seconds=1.0):
        """
        app_keywords: only count apps whose Windows id contains one of these
                      words. Use an empty list to react to ANY app playing media.
        """
        super().__init__(daemon=True)
        self.keywords = [k.lower() for k in app_keywords]
        self.poll_seconds = poll_seconds
        self.playing = False
        self.available = MediaManager is not None
        self.problem = ""
        if not self.available:
            self.problem = f"Windows media packages not available ({_IMPORT_ERROR})"
        self._quit = threading.Event()

    def stop(self):
        self._quit.set()

    def run(self):
        if not self.available:
            return
        try:
            asyncio.run(self._loop())
        except Exception as e:
            self.playing = False
            self.problem = f"media watcher stopped: {e!r}"
            print(self.problem)

    async def _loop(self):
        manager = await MediaManager.request_async()
        while not self._quit.is_set():
            try:
                self.playing = self._is_playing(manager)
            except Exception:
                self.playing = False
            await asyncio.sleep(self.poll_seconds)

    def _is_playing(self, manager):
        for session in manager.get_sessions():
            app_id = (session.source_app_user_model_id or "").lower()
            if self.keywords and not any(k in app_id for k in self.keywords):
                continue
            info = session.get_playback_info()
            if info.playback_status == PlaybackStatus.PLAYING:
                return True
        return False


if __name__ == "__main__":
    if MediaManager is None:
        print("Can't read Windows media sessions:", _IMPORT_ERROR)
        print("Run:  pip install -r requirements.txt")
        raise SystemExit(1)

    async def show():
        manager = await MediaManager.request_async()
        while True:
            sessions = list(manager.get_sessions())
            if not sessions:
                print("(no media sessions - open Spotify and press play)")
            for s in sessions:
                status = s.get_playback_info().playback_status
                print(f"{s.source_app_user_model_id:50} {getattr(status, 'name', status)}")
            print("-" * 30)
            await asyncio.sleep(2)

    try:
        asyncio.run(show())
    except KeyboardInterrupt:
        pass