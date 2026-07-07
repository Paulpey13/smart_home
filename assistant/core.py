"""Main orchestration: wake word -> record -> STT -> streamed LLM + tools -> TTS.

Latency design:
- wake word runs offline (Vosk, grammar restricted to the wake phrases);
- the LLM answer is streamed: each finished sentence goes straight to TTS
  while the model is still generating, and playback is pipelined;
- Tuya token is pre-warmed at startup and the HTTP connection is reused;
- conversation archiving (summary by the light model) runs in a background
  thread so it never delays a command.

Conversation lifecycle:
- a conversation stays open across several wake words;
- after `conversation_idle_min` minutes without interaction (or at shutdown)
  it is summarized and archived in the memory store;
- summaries of past conversations are injected in the system prompt, and the
  LLM can dig into full transcripts with search_memory/read_conversation.
"""

import threading
import time

from .audio.claps import ClapDetector
from .audio.microphone import Microphone
from .audio.recorder import CommandRecorder
from .audio.speaker import Speaker, beep
from .audio.wake_word import WakeWordListener, load_vosk_model
from .brain.mistral_client import Brain
from .brain.prompts import build_system_prompt
from .home.controller import HomeController
from .home.registry import HomeRegistry
from .home.tuya import TuyaClient
from .memory.store import MemoryStore
from .timers import TimerManager
from .tools import Toolbox


class Assistant:
    def __init__(self, settings):
        self.settings = settings

        self.brain = Brain(settings.mistral_api_key, settings.models)
        self.speaker = Speaker(self.brain, settings.tts)
        self.memory = MemoryStore(settings.db_path)
        self.timers = TimerManager(self.speaker)

        registry = HomeRegistry(settings.devices, settings.scenes)
        self.tuya = TuyaClient(
            settings.tuya_access_id,
            settings.tuya_access_secret,
            settings.tuya_base_url,
        )
        self.registry = registry
        self.controller = HomeController(registry, self.tuya)
        self.toolbox = Toolbox(self.controller, self.memory, self.timers)

        audio_cfg = settings.audio
        self.mic = Microphone(
            sample_rate=audio_cfg.get("sample_rate", 16000),
            block_size=audio_cfg.get("block_size", 4000),
        )
        self.recorder = CommandRecorder(audio_cfg)
        self.follow_up_enabled = audio_cfg.get("follow_up_enabled", True)
        self.follow_up_sec = audio_cfg.get("follow_up_sec", 6)

        # Clap patterns: {count: [actions]}, detection runs during wake-wait.
        claps_cfg = settings.claps
        self.clap_actions = {
            int(count): actions
            for count, actions in (claps_cfg.get("actions") or {}).items()
        }
        self.clap_detector = (
            ClapDetector(claps_cfg, self.mic.sample_rate)
            if claps_cfg.get("enabled", False) and self.clap_actions
            else None
        )

        self.idle_sec = settings.memory.get("conversation_idle_min", 5) * 60
        self.max_history = settings.memory.get("max_history_messages", 24)
        self.recent_summaries_n = settings.memory.get("recent_summaries", 8)

        # Conversation state (guarded by _conv_lock: main loop, idle archiver).
        self._conv_lock = threading.RLock()
        self.conversation_id = None
        self.history = []
        self.system_prompt = ""
        self.last_interaction = 0.0
        self._running = True

        threading.Thread(target=self._warm_up, daemon=True).start()
        threading.Thread(target=self._idle_archiver, daemon=True).start()

    # ------------------------------------------------------------------
    # Background workers
    # ------------------------------------------------------------------
    def _warm_up(self):
        """Fetch the Tuya token before the first command needs it."""
        try:
            self.tuya.token()
        except Exception as e:
            print(f"  (avertissement : Tuya injoignable au demarrage : {e})")

    def _idle_archiver(self):
        """Archive idle conversations without blocking the voice loop."""
        while self._running:
            time.sleep(20)
            with self._conv_lock:
                idle = (
                    self.conversation_id is not None
                    and time.time() - self.last_interaction > self.idle_sec
                )
            if idle:
                self._archive_conversation()

    # ------------------------------------------------------------------
    # Conversation lifecycle
    # ------------------------------------------------------------------
    def _open_conversation(self):
        with self._conv_lock:
            # Hot-reload devices/scenes: config edits apply without restart.
            try:
                self.settings.reload_home()
                self.registry.devices = self.settings.devices
                self.registry.scenes = self.settings.scenes
            except Exception as e:
                print(f"  (rechargement config impossible : {e})")
            self.conversation_id = self.memory.start_conversation()
            self.history = []
            memories = self.memory.recent_summaries(self.recent_summaries_n)
            self.system_prompt = build_system_prompt(
                self.settings.name, self.registry, memories
            )

    def _archive_conversation(self):
        with self._conv_lock:
            conv_id = self.conversation_id
            self.conversation_id = None
            self.history = []
        if conv_id is None:
            return

        if self.memory.message_count(conv_id) == 0:
            self.memory.delete_conversation(conv_id)
            return

        try:
            transcript = self.memory.transcript_for_summary(conv_id)
            summary, topics = self.brain.summarize_conversation(transcript)
            self.memory.end_conversation(conv_id, summary, topics)
            print(f"  [memoire] conversation {conv_id} archivee : {summary}")
        except Exception as e:
            self.memory.end_conversation(conv_id, "", [])
            print(f"  [memoire] resume impossible ({e}), conversation gardee brute.")

    def _ensure_conversation(self):
        with self._conv_lock:
            if self.conversation_id is None:
                self._open_conversation()
            elif time.time() - self.last_interaction > self.idle_sec:
                self._archive_conversation()
                self._open_conversation()

    def _trim_history(self):
        """Keep the LLM context bounded; full log stays in SQLite anyway.

        Trims on user-message boundaries so tool-call sequences are never cut
        in the middle (a dangling tool message would break the API call).
        """
        if len(self.history) <= self.max_history:
            return
        excess = len(self.history) - self.max_history
        cut = None
        for i, msg in enumerate(self.history):
            role = msg.get("role") if isinstance(msg, dict) else "assistant"
            if role == "user" and i >= excess:
                cut = i
                break
        if cut:
            self.history = self.history[cut:]

    # ------------------------------------------------------------------
    # One user turn
    # ------------------------------------------------------------------
    def _handle_text(self, user_text):
        """LLM turn: streamed reply is spoken while it is being generated."""
        with self._conv_lock:
            self._ensure_conversation()
            self.last_interaction = time.time()

            self.memory.add_message(self.conversation_id, "user", user_text)
            self.history.append({"role": "user", "content": user_text})
            self._trim_history()
            self.toolbox.active_conversation_id = self.conversation_id

            reply = self.brain.chat_stream(
                self.system_prompt,
                self.history,
                self.toolbox,
                on_sentence=self.speaker.speak_async,
            )
            self.memory.add_message(self.conversation_id, "assistant", reply)
            self.last_interaction = time.time()

        self.speaker.wait_done()
        self.last_interaction = time.time()
        return reply

    def _capture_command(self, onset_sec=None):
        """Record from mic, transcribe. Returns ('', 0.0) if nothing usable."""
        frames, has_voice = self.recorder.record(self.mic, onset_sec=onset_sec)
        if not has_voice:
            return "", 0.0
        t0 = time.time()
        wav_bytes = CommandRecorder.to_wav_bytes(frames, self.mic.sample_rate)
        text = self.brain.transcribe(wav_bytes)
        return text, time.time() - t0

    # ------------------------------------------------------------------
    # Main loops
    # ------------------------------------------------------------------
    def run(self):
        print("Chargement du modele Vosk (detection locale du wake word)...")
        model = load_vosk_model(
            self.settings.wake.get("vosk_model", "vosk-model-small-fr-0.22")
        )
        wake = WakeWordListener(
            model,
            self.settings.wake.get("phrases", ["jarvis"]),
            self.mic.sample_rate,
            use_grammar=self.settings.wake.get("use_grammar", True),
        )

        self.mic.start()
        phrases = ", ".join(f"'{p}'" for p in wake.phrases[:3])
        print(f"\n=== {self.settings.name} en ecoute : dis {phrases} ===")
        print(
            f"    {len(self.registry.devices)} device(s), "
            f"{len(self.registry.scenes)} scene(s), "
            f"{self.memory.conversation_count()} conversation(s) en memoire."
        )
        if self.clap_detector:
            counts = ", ".join(str(c) for c in sorted(self.clap_actions))
            print(f"    Claps actifs : sequences de {counts} claps.")
        print("    Ctrl+C pour quitter.\n")

        try:
            while True:
                try:
                    self._voice_round(wake)
                except KeyboardInterrupt:
                    raise
                except Exception as e:
                    print(f"  Erreur inattendue : {e}")
                    time.sleep(1)
        except KeyboardInterrupt:
            print("\nArret...")
        finally:
            self._running = False
            self.mic.stop()
            self.timers.cancel_all()
            self._archive_conversation()
            self.memory.close()
            print("A bientot.")

    def _handle_claps(self, count):
        """Execute the actions mapped to a clap count (no LLM, instant)."""
        actions = self.clap_actions.get(count)
        if not actions:
            counts = ", ".join(str(c) for c in sorted(self.clap_actions))
            print(f"  [claps] {count} claps, aucune action configuree (config : {counts})")
            return
        print(f"  [claps] {count} claps detectes")
        beep(1200, 0.08)

        def execute():
            try:
                results = self.controller.run_actions(actions)
                print("  [claps] " + " ".join(results))
            except Exception as e:
                print(f"  [claps] erreur : {e}")

        # Background thread: the mic goes back to listening immediately.
        threading.Thread(target=execute, daemon=True).start()

    def _voice_round(self, wake):
        """One wake -> dialogue cycle (or a clap pattern shortcut)."""
        print("  En attente du wake word...")
        event, value = wake.wait(self.mic, self.clap_detector)
        if event == "claps":
            self._handle_claps(value)
            return

        # Beep = "I am listening", then drop anything captured meanwhile
        # (including the beep itself) so the recording starts clean.
        beep()
        self.mic.drain()
        print("  >> Oui ? (parle apres le bip)")

        first_turn = True
        while True:
            onset = None if first_turn else self.follow_up_sec
            first_turn = False
            try:
                user_text, stt_sec = self._capture_command(onset_sec=onset)
            except Exception as e:
                print(f"  Erreur de transcription : {e}")
                break
            if not user_text:
                print(
                    f"  (rien entendu : niveau micro max : "
                    f"{self.recorder.last_max_rms:.0f}, seuil : "
                    f"{self.recorder.silence_threshold}. Si tu parlais, "
                    f"baisse silence_threshold dans config/assistant.yaml "
                    f"ou lance : python main.py --mic-test)"
                )
                break

            print(f"  Toi : {user_text}")
            t0 = time.time()
            try:
                self._handle_text(user_text)
            except Exception as e:
                print(f"  Erreur LLM : {e}")
                self.speaker.say("Desole, j'ai eu un probleme technique.")
                break
            print(f"  (stt {stt_sec:.1f}s | reponse {time.time() - t0:.1f}s)")

            self.mic.drain()  # do not hear our own voice
            if not self.follow_up_enabled:
                break
        print()

    def run_text(self):
        """Text REPL, handy to test tools and memory without a microphone."""
        print(f"\n=== {self.settings.name} (mode texte) : 'quit' pour sortir ===\n")
        try:
            while True:
                try:
                    user_text = input("Toi > ").strip()
                except EOFError:
                    break
                if not user_text:
                    continue
                if user_text.lower() in ("quit", "exit", "q"):
                    break
                try:
                    self._handle_text(user_text)
                except Exception as e:
                    print(f"Erreur : {e}")
        except KeyboardInterrupt:
            pass
        finally:
            self._running = False
            self.timers.cancel_all()
            self._archive_conversation()
            self.memory.close()
            print("A bientot.")
