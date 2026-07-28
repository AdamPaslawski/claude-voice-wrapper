"""Background hype music (--fetty) while Claude runs tools.

Separate from tts.Speaker because Speaker holds a single process slot and
music must loop alongside the TTS lifecycle, killable independently. When
not requested (the default), every method is a no-op so callers never need
to guard with a flag check.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import Optional

_CACHE_DIR = Path.home() / ".cache" / "claudio" / "music"
_TRACK = _CACHE_DIR / "trap-queen.m4a"
_SEARCH = "ytsearch1:Fetty Wap Trap Queen official audio"
_VOLUME = 40  # music must sit well under TTS speech
_DOWNLOAD_TIMEOUT = 120


def _find_music_player(track: Path) -> Optional[list[str]]:
    if shutil.which("mpv"):
        return [
            "mpv",
            "--no-terminal",
            "--really-quiet",
            f"--volume={_VOLUME}",
            "--loop-file=inf",
            "--",
            str(track),
        ]
    if shutil.which("ffplay"):
        return [
            "ffplay",
            "-nodisp",
            "-loglevel",
            "quiet",
            "-volume",
            str(_VOLUME),
            "-loop",
            "0",
            str(track),
        ]
    return None


class MusicPlayer:
    """Loops a cached track while Claude works; hard-stops on demand.

    The track is fetched once via yt-dlp (a soft dependency, like mpv for
    the Speaker) and cached under ~/.cache/claudio/music/.
    """

    def __init__(self, requested: bool = False):
        self._requested = requested
        self._proc: Optional[subprocess.Popen] = None
        self._download_failed = False

    @property
    def enabled(self) -> bool:
        return (
            self._requested
            and _TRACK.exists()
            and _find_music_player(_TRACK) is not None
        )

    @property
    def needs_download(self) -> bool:
        return self._requested and not _TRACK.exists()

    def describe_disabled_reason(self) -> str:
        if not self._requested:
            return ""
        if not _TRACK.exists():
            if self._download_failed:
                return "Music download failed — running without music."
            if shutil.which("yt-dlp") is None:
                return (
                    "yt-dlp not found — music disabled. "
                    "Install it with: pip install yt-dlp"
                )
            return "Music track not downloaded — running without music."
        if _find_music_player(_TRACK) is None:
            return (
                "Neither mpv nor ffplay found on PATH — music disabled. "
                "Install one with: brew install mpv  (macOS) or apt install mpv (Linux)."
            )
        return ""

    async def ensure_ready(self) -> None:
        """Download the track if missing. Never raises; failure disables music."""
        if not self._requested or _TRACK.exists():
            return
        if shutil.which("yt-dlp") is None:
            return
        try:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            result = await asyncio.to_thread(
                subprocess.run,
                [
                    "yt-dlp",
                    "-x",
                    "--audio-format",
                    "m4a",
                    "--no-playlist",
                    "-o",
                    str(_CACHE_DIR / "trap-queen.%(ext)s"),
                    _SEARCH,
                ],
                capture_output=True,
                timeout=_DOWNLOAD_TIMEOUT,
            )
            if result.returncode != 0 or not _TRACK.exists():
                self._download_failed = True
        except (subprocess.TimeoutExpired, OSError):
            self._download_failed = True

    def start(self) -> None:
        """Begin looping playback. No-op if disabled or already playing."""
        if not self.enabled:
            return
        if self._proc is not None and self._proc.poll() is None:
            return
        cmd = _find_music_player(_TRACK)
        assert cmd is not None  # guaranteed by self.enabled
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def stop(self) -> None:
        """Kill playback immediately. Idempotent."""
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.kill()
        self._proc = None
