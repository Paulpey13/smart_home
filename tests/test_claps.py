import numpy as np

from assistant.audio.claps import ClapDetector

SR = 16000


def make_signal(clap_times, noise_amp=50, dur=4.0, peak=15000):
    n = int(SR * dur)
    rng = np.random.default_rng(0)
    sig = rng.uniform(-noise_amp, noise_amp, n)
    for t in clap_times:
        i = int(t * SR)
        burst_len = int(0.020 * SR)
        decay = np.exp(-np.linspace(0, 6, burst_len))
        sig[i:i + burst_len] += rng.uniform(-1, 1, burst_len) * peak * decay
    return sig.astype(np.int16)


def run(sig, cfg=None):
    det = ClapDetector(cfg or {}, SR)
    patterns = []
    for start in range(0, len(sig), 4000):
        result = det.process(sig[start:start + 4000].tobytes())
        if result:
            patterns.append(result)
    return patterns, det.total_claps


def test_two_claps():
    patterns, total = run(make_signal([0.5, 1.0]))
    assert patterns == [2]
    assert total == 2


def test_three_claps():
    patterns, _ = run(make_signal([0.5, 0.9, 1.3]))
    assert patterns == [3]


def test_four_claps():
    patterns, _ = run(make_signal([0.5, 0.9, 1.3, 1.7]))
    assert patterns == [4]


def test_single_clap_ignored():
    patterns, total = run(make_signal([1.0]))
    assert patterns == []
    assert total == 1  # detected but not reported as a pattern


def test_speech_rejected():
    rng = np.random.default_rng(1)
    envelope = np.abs(np.sin(np.linspace(0, 20, SR * 3)))
    speech = (rng.uniform(-1, 1, SR * 3) * 9000 * envelope).astype(np.int16)
    _, total = run(speech)
    assert total == 0


def test_claps_too_far_apart():
    patterns, _ = run(make_signal([0.5, 2.5]))
    assert patterns == []
