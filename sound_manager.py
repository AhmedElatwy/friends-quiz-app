import inspect
import math
import os
import struct
import threading
import wave

try:
    import winsound
except ImportError:
    winsound = None

try:
    import flet_audio as fa
except ImportError:
    fa = None

SAMPLE_RATE = 44100
SFX_NAMES = ("bravo", "click", "reveal", "win", "wrong", "tick")


def _write_wav(filepath: str, samples: list[float]):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    tmp_path = f"{filepath}.tmp"
    with wave.open(tmp_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            clamped = max(-1.0, min(1.0, s))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))
    os.replace(tmp_path, filepath)


def _tone(
    freq: float,
    duration: float,
    volume: float = 0.4,
    end_freq: float | None = None,
    waveform: str = "sine",
) -> list[float]:
    n = int(SAMPLE_RATE * duration)
    if n <= 0:
        return []
    out = []
    phase = 0.0
    attack = max(1, int(SAMPLE_RATE * 0.008))
    release = max(1, int(SAMPLE_RATE * min(0.06, duration * 0.55)))
    for i in range(n):
        t_frac = i / max(1, n - 1)
        cur_freq = freq if end_freq is None else (freq + (end_freq - freq) * t_frac)
        phase += 2.0 * math.pi * cur_freq / SAMPLE_RATE

        if waveform == "triangle":
            val = (2.0 / math.pi) * math.asin(math.sin(phase))
        elif waveform == "soft_saw":
            val = 0.65 * math.sin(phase) + 0.25 * math.sin(2.0 * phase) + 0.1 * math.sin(3.0 * phase)
        else:
            val = math.sin(phase)

        env = 1.0
        if i < attack:
            env = i / attack
        elif i > n - release:
            env = max(0.0, (n - i) / release)

        out.append(val * volume * env)
    return out


def _silence(duration: float) -> list[float]:
    return [0.0] * int(SAMPLE_RATE * duration)


def ensure_generated_sfx(sounds_dir: str):
    """Generate clean, lightweight fallback WAV sound effects if missing."""
    os.makedirs(sounds_dir, exist_ok=True)

    generators = {
        "click.wav": lambda: _tone(780, 0.045, volume=0.25, end_freq=520),
        "reveal.wav": lambda: (
            _tone(523.25, 0.11, volume=0.32, waveform="soft_saw")
            + _silence(0.02)
            + _tone(783.99, 0.16, volume=0.35, waveform="soft_saw")
        ),
        "win.wav": lambda: (
            _tone(523.25, 0.09, volume=0.35, waveform="soft_saw")
            + _tone(659.25, 0.09, volume=0.36, waveform="soft_saw")
            + _tone(783.99, 0.09, volume=0.38, waveform="soft_saw")
            + _tone(1046.50, 0.24, volume=0.42, waveform="soft_saw")
        ),
        "wrong.wav": lambda: (
            _tone(250, 0.13, volume=0.32, end_freq=210, waveform="triangle")
            + _silence(0.03)
            + _tone(195, 0.18, volume=0.34, end_freq=150, waveform="triangle")
        ),
        "tick.wav": lambda: _tone(1250, 0.032, volume=0.22, end_freq=900),
    }

    for filename, builder in generators.items():
        target = os.path.join(sounds_dir, filename)
        if not os.path.exists(target) or os.path.getsize(target) == 0:
            try:
                _write_wav(target, builder())
            except Exception as ex:
                print(f"Warning: could not generate {filename}: {ex}")


class SoundManager:
    """Async, non-blocking SFX manager supporting flet-audio (Android/cross-platform) + winsound (Windows)."""

    def __init__(self, sounds_dir: str, enabled: bool = True, page=None):
        self.sounds_dir = sounds_dir
        self.enabled = bool(enabled)
        self.page = page
        self._lock = threading.Lock()
        self._players: dict[str, object] = {}
        self._active_player = None

        ensure_generated_sfx(self.sounds_dir)
        self._init_flet_audio()

    def _init_flet_audio(self):
        if fa is None or self.page is None:
            return
        AudioCls = getattr(fa, "Audio", None)
        if AudioCls is None:
            return
        try:
            for name in SFX_NAMES:
                path = self.resolve_path(name)
                if not path:
                    continue
                rel_src = f"sounds/{os.path.basename(path)}"
                player = AudioCls(src=rel_src, autoplay=False)
                if hasattr(self.page, "services"):
                    self.page.services.append(player)
                elif hasattr(self.page, "overlay"):
                    self.page.overlay.append(player)
                self._players[name] = player
        except Exception:
            self._players.clear()

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.stop()

    def resolve_path(self, name: str) -> str | None:
        if name == "bravo":
            bravo_path = os.path.join(self.sounds_dir, "bravo.wav")
            if os.path.exists(bravo_path) and os.path.getsize(bravo_path) > 44:
                return bravo_path
            fallback = os.path.join(self.sounds_dir, "win.wav")
            return fallback if os.path.exists(fallback) else None

        filename = name if name.endswith(".wav") else f"{name}.wav"
        path = os.path.join(self.sounds_dir, filename)
        return path if os.path.exists(path) else None

    def _run_audio_coro(self, coro_fn, *args):
        if self.page is not None and hasattr(self.page, "run_task"):
            try:
                self.page.run_task(coro_fn, *args)
                return True
            except Exception:
                return False
        return False

    def stop(self):
        with self._lock:
            prev = self._active_player
            self._active_player = None
            if prev is not None and hasattr(prev, "pause"):
                try:
                    if inspect.iscoroutinefunction(prev.pause):
                        self._run_audio_coro(prev.pause)
                    else:
                        prev.pause()
                except Exception:
                    pass
            if winsound is not None:
                try:
                    winsound.PlaySound(None, winsound.SND_PURGE)
                except Exception:
                    pass

    def play(self, name: str):
        if not self.enabled:
            return

        with self._lock:
            # 1. Prefer flet-audio when installed (Android / cross-platform)
            player = self._players.get(name)
            if player is not None and hasattr(player, "play"):
                prev = self._active_player
                self._active_player = player

                async def _switch_and_play(old_p=prev, new_p=player):
                    try:
                        if old_p is not None and old_p is not new_p and hasattr(old_p, "pause"):
                            if inspect.iscoroutinefunction(old_p.pause):
                                await old_p.pause()
                            else:
                                old_p.pause()
                        if inspect.iscoroutinefunction(new_p.play):
                            await new_p.play(position=0)
                        else:
                            new_p.play()
                    except Exception:
                        pass

                if self._run_audio_coro(_switch_and_play):
                    return

            # 2. Native Windows async playback (automatically stops/replaces active clip)
            path = self.resolve_path(name)
            if path and winsound is not None:
                try:
                    winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                except Exception:
                    pass
