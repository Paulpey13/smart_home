"""Text-to-speech with a pipelined synthesis/playback queue.

Sentences are synthesized in background threads while previous ones are
playing, so long replies start sounding almost immediately. Combined with
LLM streaming (brain.chat_stream), the assistant starts answering out loud
before the model has finished writing.
"""

import base64
import os
import queue
import re
import tempfile
import threading
import time
import warnings

import numpy as np
import sounddevice as sd

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
warnings.filterwarnings("ignore", message="pkg_resources is deprecated")

try:
    import pygame

    pygame.mixer.init()
    _PYGAME_OK = True
except Exception:
    _PYGAME_OK = False

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
# The model sometimes slips markdown despite instructions; strip it so the
# TTS never reads asterisks or backticks out loud.
_MARKDOWN = re.compile(r"[*_`#]+")


def beep(frequency=880, duration=0.15, volume=0.3):
    """Short tone to signal 'I am listening'. Blocks until played."""
    try:
        sample_rate = 44100
        t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
        tone = (volume * np.sin(2 * np.pi * frequency * t)).astype(np.float32)
        # Soft fade in/out to avoid clicks.
        fade = min(500, len(tone) // 4)
        tone[:fade] *= np.linspace(0, 1, fade)
        tone[-fade:] *= np.linspace(1, 0, fade)
        sd.play(tone, sample_rate)
        sd.wait()
    except Exception:
        pass


def split_sentences(text, min_chars=40):
    """Split text into sentence chunks of at least min_chars."""
    parts = _SENTENCE_END.split(text.strip())
    chunks = []
    buf = ""
    for part in parts:
        buf = f"{buf} {part}".strip()
        if len(buf) >= min_chars:
            chunks.append(buf)
            buf = ""
    if buf:
        chunks.append(buf)
    return chunks


class Speaker:
    """Queues text chunks; synthesis runs ahead of playback."""

    def __init__(self, brain, tts_cfg):
        self.brain = brain
        self.enabled = bool(tts_cfg.get("enabled", True)) and _PYGAME_OK
        self.voice_id = tts_cfg.get("voice_id") or None
        self._queue = queue.Queue()
        self._say_lock = threading.Lock()
        self._tts_warned = False
        threading.Thread(target=self._playback_loop, daemon=True).start()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def speak_async(self, text):
        """Print a chunk and queue it (synthesis starts immediately)."""
        text = _MARKDOWN.sub("", text).strip()
        if not text:
            return
        print(f"  {text}")
        if not self.enabled:
            return

        done = threading.Event()
        holder = {"audio": None}

        def synth():
            try:
                holder["audio"] = base64.b64decode(self.brain.tts(text, self.voice_id))
            except Exception as e:
                if not self._tts_warned:
                    self._tts_warned = True
                    print(f"  (TTS indisponible : {e})")
            finally:
                done.set()

        threading.Thread(target=synth, daemon=True).start()
        self._queue.put((done, holder))

    def wait_done(self):
        """Block until everything queued so far has been played."""
        self._queue.join()

    def say(self, text):
        """Speak a full text and block until playback is done."""
        with self._say_lock:
            for chunk in split_sentences(text):
                self.speak_async(chunk)
            self.wait_done()

    # ------------------------------------------------------------------
    # Playback worker (single thread keeps chunks in order)
    # ------------------------------------------------------------------
    def _playback_loop(self):
        while True:
            done, holder = self._queue.get()
            try:
                done.wait(timeout=30)
                if holder["audio"]:
                    self._play_mp3(holder["audio"])
            finally:
                self._queue.task_done()

    def _play_mp3(self, mp3_bytes):
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
        tmp.write(mp3_bytes)
        tmp.close()
        try:
            pygame.mixer.music.load(tmp.name)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.05)
            pygame.mixer.music.unload()
        except Exception as e:
            print(f"  (lecture audio impossible : {e})")
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
