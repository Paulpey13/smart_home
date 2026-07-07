import numpy as np

from assistant.audio.recorder import CommandRecorder


class FakeMic:
    """Yields blocks with the given RMS-ish levels, last one repeated."""

    def __init__(self, levels, block_samples=4000):
        self.blocks = [
            (np.ones(block_samples, dtype="int16") * level).tobytes()
            for level in levels
        ]
        self.i = 0

    def read(self, timeout=None):
        block = self.blocks[min(self.i, len(self.blocks) - 1)]
        self.i += 1
        return block

    @staticmethod
    def rms(data):
        arr = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        return float(np.sqrt(np.mean(arr ** 2)))


CFG = {
    "command_max_sec": 10,
    "silence_threshold": 250,
    "silence_sec": 0.01,
    "speech_onset_sec": 0.5,
}


def test_silence_only_reports_no_voice():
    recorder = CommandRecorder(CFG)
    _, has_voice = recorder.record(FakeMic([10] * 100))
    assert has_voice is False
    assert recorder.last_max_rms < 250


def test_voice_after_delay_is_captured():
    recorder = CommandRecorder(CFG)
    frames, has_voice = recorder.record(FakeMic([10, 10, 800, 800, 10, 10]))
    assert has_voice is True
    assert recorder.last_max_rms >= 800
    assert len(frames) >= 3


def test_wav_bytes_header():
    data = CommandRecorder.to_wav_bytes([b"\x00\x01" * 100], sample_rate=16000)
    assert data[:4] == b"RIFF"
    assert data[8:12] == b"WAVE"
