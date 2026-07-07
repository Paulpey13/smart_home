"""Offline wake word detection with Vosk (no API call while idle)."""

import json

import vosk

from ..settings import MODELS_DIR


def load_vosk_model(model_name):
    vosk.SetLogLevel(-1)
    local_path = MODELS_DIR / model_name
    if local_path.is_dir():
        return vosk.Model(str(local_path))
    try:
        # vosk downloads the model automatically into its cache
        return vosk.Model(model_name=model_name)
    except Exception:
        raise SystemExit(
            f"Modele Vosk introuvable.\n"
            f"  Telecharger : https://alphacephei.com/vosk/models\n"
            f"  Extraire dans : {local_path}\n"
        )


class WakeWordListener:
    def __init__(self, model, phrases, sample_rate=16000, use_grammar=True):
        self.model = model
        self.phrases = [p.lower() for p in phrases]
        self.sample_rate = sample_rate
        # Restricting the recognizer to a grammar of the wake phrases only
        # makes detection far more reliable and cheaper than full dictation.
        self.grammar = (
            json.dumps([*self.phrases, "[unk]"]) if use_grammar else None
        )

    def _new_recognizer(self):
        if self.grammar:
            try:
                return vosk.KaldiRecognizer(self.model, self.sample_rate, self.grammar)
            except Exception:
                self.grammar = None
        return vosk.KaldiRecognizer(self.model, self.sample_rate)

    def _detected(self, text):
        t = text.lower()
        return any(p in t for p in self.phrases)

    def wait(self, mic, clap_detector=None):
        """Block until a wake phrase or a clap pattern is heard.

        Returns ("wake", None) or ("claps", count). Each audio block is fed
        to both Vosk and the clap detector, so both run on a single stream.
        """
        recognizer = self._new_recognizer()
        while True:
            data = mic.read()

            if clap_detector is not None:
                count = clap_detector.process(data)
                if count:
                    mic.drain()
                    return "claps", count

            if recognizer.AcceptWaveform(data):
                result = json.loads(recognizer.Result())
                if self._detected(result.get("text", "")):
                    mic.drain()
                    return "wake", None
            else:
                partial = json.loads(recognizer.PartialResult())
                if self._detected(partial.get("partial", "")):
                    mic.drain()
                    return "wake", None
