"""Record a spoken command: wait for speech onset, stop on trailing silence."""

import io
import time
import wave


class CommandRecorder:
    def __init__(self, audio_cfg):
        self.max_sec = audio_cfg.get("command_max_sec", 10)
        self.silence_threshold = audio_cfg.get("silence_threshold", 250)
        self.silence_sec = audio_cfg.get("silence_sec", 1.2)
        self.onset_sec = audio_cfg.get("speech_onset_sec", 5)
        # Highest RMS level seen during the last record() call, for diagnostics.
        self.last_max_rms = 0.0

    def record(self, mic, max_sec=None, onset_sec=None):
        """Record one command.

        Phase A: wait up to onset_sec for the user to start speaking
                 (RMS above silence_threshold).
        Phase B: record until silence_sec of trailing silence or max_sec.

        Returns (frames, has_voice). has_voice is False if the user never
        spoke above the threshold (caller can skip the STT call).
        """
        max_sec = max_sec or self.max_sec
        onset_sec = onset_sec or self.onset_sec
        frames = []
        self.last_max_rms = 0.0

        # Phase A: speech onset (frames are kept so the start is not cut).
        t_start = time.time()
        onset = False
        while time.time() - t_start < onset_sec:
            data = mic.read()
            frames.append(data)
            level = mic.rms(data)
            self.last_max_rms = max(self.last_max_rms, level)
            if level > self.silence_threshold:
                onset = True
                break
        if not onset:
            return frames, False

        # Phase B: record until trailing silence or timeout.
        t_voice_start = time.time()
        t_last_voice = time.time()
        while True:
            data = mic.read()
            frames.append(data)
            level = mic.rms(data)
            self.last_max_rms = max(self.last_max_rms, level)
            if level > self.silence_threshold:
                t_last_voice = time.time()

            if time.time() - t_voice_start > max_sec:
                break
            if time.time() - t_last_voice > self.silence_sec:
                break

        return frames, True

    @staticmethod
    def to_wav_bytes(frames, sample_rate=16000, channels=1):
        """Encode frames as an in-memory wav (no disk I/O)."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(b"".join(frames))
        return buf.getvalue()
