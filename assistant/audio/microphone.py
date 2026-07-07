"""Continuous microphone capture into a thread-safe queue."""

import queue

import numpy as np
import sounddevice as sd


class Microphone:
    def __init__(self, sample_rate=16000, block_size=4000, channels=1):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.channels = channels
        self._queue = queue.Queue()
        self._stream = None

    def _callback(self, indata, frames, time_info, status):
        self._queue.put(bytes(indata))

    def start(self):
        self._stream = sd.RawInputStream(
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            dtype="int16",
            channels=self.channels,
            callback=self._callback,
        )
        self._stream.start()

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def read(self, timeout=None):
        """Block until the next audio chunk is available."""
        return self._queue.get(timeout=timeout)

    def drain(self):
        """Discard everything captured so far (e.g. the assistant's own voice)."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    @staticmethod
    def rms(data):
        arr = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        if len(arr) == 0:
            return 0.0
        return float(np.sqrt(np.mean(arr ** 2)))
