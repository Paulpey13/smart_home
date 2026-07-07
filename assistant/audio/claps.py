"""Hand clap detection on the raw microphone stream (offline, zero API).

A clap is a short broadband transient: a sharp amplitude spike well above
the ambient noise floor that decays within ~100 ms. The stream is analyzed
in 8 ms sub-frames so several claps inside one 250 ms block are separated.
Each candidate onset is confirmed by checking that the signal decays fast
(rejects speech and music, which sustain energy). The ambient noise floor
is tracked with an exponential moving average, so sensitivity adapts to
the room.

A sequence ends after max_gap_sec of silence; if it contains 2 or more
confirmed claps, the count is reported to the caller, which maps it to
configured actions (2 claps -> toggle a light, 3 -> a scene, ...).
Single claps are ignored on purpose: too many false positives (door,
object dropped).
"""

import numpy as np

_FRAME_SEC = 0.008
_HISTORY_FRAMES = 64        # ~0.5 s of (peak, rms) history
_CONFIRM_FRAMES = 13        # decay judged ~104 ms after the onset
_DECAY_START = 6            # decay window: 48..104 ms after onset


class ClapDetector:
    def __init__(self, cfg, sample_rate=16000):
        self.sample_rate = sample_rate
        self.min_peak = float(cfg.get("min_peak", 6000))
        self.peak_over_noise = float(cfg.get("peak_over_noise", 8))
        self.min_gap_sec = float(cfg.get("min_gap_sec", 0.15))
        self.max_gap_sec = float(cfg.get("max_gap_sec", 0.8))
        self.decay_ratio = float(cfg.get("decay_ratio", 0.25))

        self.frame_len = max(1, int(sample_rate * _FRAME_SEC))
        self._min_gap_frames = max(
            1, int(self.min_gap_sec * sample_rate / self.frame_len)
        )

        self._noise = 200.0     # EMA of quiet-frame RMS
        self._history = []      # rolling (peak, rms) of recent frames
        self._frame_idx = 0     # absolute index of the next frame
        self._last_onset = -(10 ** 9)
        self._pending = []      # (onset_idx, peak) awaiting decay check
        self._claps = []        # confirmed clap times, in seconds
        self.total_claps = 0    # lifetime counter (used by --mic-test)

    @property
    def noise_floor(self):
        return self._noise

    def process(self, block_bytes):
        """Feed one audio block. Returns a completed clap count (>= 2) or None."""
        arr = np.frombuffer(block_bytes, dtype=np.int16).astype(np.float32)
        n = len(arr) // self.frame_len
        if n:
            frames = arr[: n * self.frame_len].reshape(n, self.frame_len)
            peaks = np.abs(frames).max(axis=1)
            rmss = np.sqrt(np.mean(frames * frames, axis=1))
            for peak, rms in zip(peaks, rmss):
                self._step(float(peak), float(rms))

        # A sequence is complete after max_gap of silence, once no candidate
        # is still waiting for its decay confirmation.
        now = self._frame_idx * self.frame_len / self.sample_rate
        if (
            self._claps
            and not self._pending
            and now - self._claps[-1] > self.max_gap_sec
        ):
            count = len(self._claps)
            self._claps = []
            if count >= 2:
                return count
        return None

    # ------------------------------------------------------------------
    # Per 8 ms frame
    # ------------------------------------------------------------------
    def _step(self, peak, rms):
        idx = self._frame_idx
        self._frame_idx += 1
        self._history.append((peak, rms))
        if len(self._history) > _HISTORY_FRAMES:
            self._history.pop(0)

        threshold = max(self.min_peak, self.peak_over_noise * self._noise)

        if peak > threshold and idx - self._last_onset >= self._min_gap_frames:
            self._last_onset = idx
            self._pending.append((idx, peak))
        elif peak < 3 * self._noise or peak < self.min_peak / 4:
            # Quiet frame: track the ambient noise floor.
            self._noise = 0.98 * self._noise + 0.02 * max(rms, 1.0)

        self._confirm_pending(idx)

    def _confirm_pending(self, idx):
        """Confirm onsets whose decay window has been fully observed."""
        still_pending = []
        for onset, peak in self._pending:
            if idx - onset < _CONFIRM_FRAMES:
                still_pending.append((onset, peak))
                continue
            # Mean RMS 48..104 ms after the onset must be far below the peak:
            # a clap dies out, speech and music sustain.
            base = self._frame_idx - len(self._history)
            lo = max(0, onset + _DECAY_START - base)
            hi = max(0, onset + _CONFIRM_FRAMES - base)
            window = self._history[lo:hi]
            if window:
                decay_rms = sum(r for _, r in window) / len(window)
                if decay_rms < self.decay_ratio * peak:
                    self._claps.append(onset * self.frame_len / self.sample_rate)
                    self.total_claps += 1
        self._pending = still_pending
