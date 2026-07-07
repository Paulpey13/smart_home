"""Entry point of the smart home voice assistant.

Usage:
    python main.py            voice mode (wake word + microphone)
    python main.py --text     text mode (typed REPL, for testing)
    python main.py --no-tts   voice mode without spoken replies
    python main.py --mic-test show live microphone levels to calibrate silence_threshold
"""

import argparse

from assistant.core import Assistant
from assistant.settings import Settings


def mic_test(settings):
    """Print live RMS levels so the user can tune audio.silence_threshold."""
    from assistant.audio.microphone import Microphone

    audio_cfg = settings.audio
    threshold = audio_cfg.get("silence_threshold", 250)
    mic = Microphone(
        sample_rate=audio_cfg.get("sample_rate", 16000),
        block_size=audio_cfg.get("block_size", 4000),
    )
    mic.start()
    print(f"\nTest micro — seuil actuel : {threshold}. Parle normalement.")
    print("Le niveau doit depasser nettement le seuil quand tu parles,")
    print("et rester en dessous quand tu te tais. Ctrl+C pour quitter.\n")
    try:
        while True:
            level = mic.rms(mic.read())
            bar = "#" * min(60, int(level / 25))
            marker = " <-- PAROLE" if level > threshold else ""
            print(f"  {level:6.0f} |{bar}{marker}")
    except KeyboardInterrupt:
        print("\nFin du test.")
    finally:
        mic.stop()


def main():
    parser = argparse.ArgumentParser(description="Assistant vocal maison (Jarvis)")
    parser.add_argument("--text", action="store_true", help="mode texte (sans micro)")
    parser.add_argument("--no-tts", action="store_true", help="desactive la synthese vocale")
    parser.add_argument("--mic-test", action="store_true", help="calibration du niveau micro")
    args = parser.parse_args()

    settings = Settings()
    if args.mic_test:
        mic_test(settings)
        return
    errors = settings.validate()
    if errors:
        for error in errors:
            print(f"Erreur de configuration : {error}")
        raise SystemExit(1)

    if args.no_tts:
        settings.tts["enabled"] = False

    assistant = Assistant(settings)
    if args.text:
        assistant.run_text()
    else:
        assistant.run()


if __name__ == "__main__":
    main()
