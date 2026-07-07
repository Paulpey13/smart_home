# Smart Home : a Jarvis-style home voice assistant

Whole-house voice assistant: local wake word ("Jarvis", "Ok Mistral"...),
understanding and replies through the Mistral API, Tuya smart device control,
long-term conversation memory, scenes/moods, hand clap shortcuts, voice timers.

## How it works

```
microphone (always on)
  └─ Vosk (local, offline) ──> wake word detection          [0 API calls while idle]
  └─ clap detector (local) ──> 2/3/4 claps -> direct actions
       └─ command recording (ends on silence)
            └─ Voxtral STT ──> text
                 └─ Mistral Large (streamed) + tools ──> action / reply
                      ├─ home tools   : control_device, get_device_status, activate_scene
                      ├─ memory tools : search_memory, read_conversation
                      ├─ timers       : set_timer, cancel_timer, list_timers
                      └─ Voxtral TTS (cloned voice) ──> spoken reply
```

After each reply, a short follow-up window stays open: you can keep talking
without repeating the wake word.

## Claps

While idle, the microphone also detects clap sequences, 100% locally (zero
API): a clap is a short broadband spike that dies out within ~100 ms, which
distinguishes it from speech. The threshold adapts to the ambient noise.

Configured in `config/assistant.yaml`, `claps` section:

```yaml
actions:
  2:                       # 2 claps: toggle the living room plug
    - device: prise_salon
      action: toggle
  3:                       # 3 claps: good night scene
    - scene: bonne_nuit
```

A single clap is ignored on purpose (slamming door, dropped object).
Calibrate with `python main.py --mic-test`: every detected clap is displayed.

## Long-term memory (token efficient)

Two levels, stored in `data/memory.db` (SQLite):

1. **Light index**: every finished conversation is summarized by
   `mistral-small` (2-3 sentences + keywords). The latest summaries are
   injected in the system prompt: the assistant "remembers" recent topics
   for a handful of tokens.
2. **Full archive**: every transcript is kept. When needed, the LLM calls
   `search_memory` (FTS5 full-text search) then `read_conversation` to
   re-read the details of a past discussion.

A conversation is archived after 5 minutes of inactivity (configurable) or
when the program stops.

## Project layout

```
smart_home/
├── main.py                  entry point
├── .env                     API keys (Mistral + Tuya), never committed
├── Dockerfile               container image (see Docker section)
├── config/
│   ├── assistant.yaml       wake words, models, voice, audio, claps, memory
│   ├── devices.yaml         devices: Tuya ids, codes, spoken aliases, rooms
│   └── scenes.yaml          scenes / moods (cinema mode, good night...)
├── assistant/
│   ├── core.py              main loop (wake -> STT -> LLM -> TTS)
│   ├── settings.py          .env + YAML loading
│   ├── tools.py             tools exposed to the LLM
│   ├── timers.py            voice timers
│   ├── audio/               mic, wake word (Vosk), claps, recorder, speaker
│   ├── brain/               Mistral client (STT, streamed chat+tools, TTS) and prompts
│   ├── memory/              SQLite conversation store (FTS5)
│   └── home/                Tuya client, device/scene registry, controller
├── scripts/
│   └── tuya_inspect.py      lists a Tuya device's state and command codes
├── tests/                   pytest suite (claps, memory, audio, registry)
├── data/                    memory.db (created automatically)
├── models/                  (optional) manually extracted Vosk model
└── legacy/                  old prototypes
```

## Install

```bash
pip install -r requirements.txt
python main.py
```

On first run, Vosk downloads the French model automatically. Otherwise:
download `vosk-model-small-fr-0.22` from https://alphacephei.com/vosk/models
and extract it into `models/`.

The `.env` file must contain (see `.env.example`):

```
MISTRAL_API_KEY=...
ACCESS_ID=...        # Tuya IoT platform
ACCESS_SECRET=...
DEVICE_ID=...        # used by ${DEVICE_ID} in devices.yaml
```

## Usage

```bash
python main.py            # full voice mode
python main.py --text     # text REPL, handy to test tools and memory
python main.py --no-tts   # voice mode with written replies only
python main.py --mic-test # calibrate silence_threshold and claps (live levels)
```

## Docker

```bash
docker build -t smart-home .
docker run --rm -it \
  --env-file .env \
  --device /dev/snd \
  -v smart_home_data:/app/data \
  -v smart_home_models:/app/models \
  smart-home
```

Notes:
- `--device /dev/snd` passes the sound card through (Linux host). On Windows
  or macOS, Docker has no direct microphone access: run natively there, or
  target a Linux box (Raspberry Pi in the living room is the natural fit).
- The two named volumes persist the conversation memory and the Vosk model
  across container rebuilds.
- Text mode works anywhere: `docker run --rm -it --env-file .env smart-home
  python main.py --text --no-tts`.

## Latency optimizations

- **Grammar-restricted wake word**: Vosk only recognizes the wake phrases
  (`wake.use_grammar`), more reliable and cheaper on CPU.
- **Streamed replies**: the LLM is called in streaming mode; every finished
  sentence goes straight to speech synthesis while the model keeps writing,
  and playback is pipelined (the next sentence is synthesized while the
  previous one plays).
- **Tuya**: token pre-warmed at startup, HTTP connection reused.
- **Background archiving**: summarizing an idle conversation never delays
  a new command.
- **In-memory STT** (no temp file) and transcription skipped when nothing
  above the threshold was captured.
- Timings are printed after each turn: `(stt 0.8s | reponse 2.1s)`.

Spoken examples:
- "Jarvis, allume la lampe du salon"
- "Ok Mistral, mode cinema"
- "Jarvis, mets un minuteur de 10 minutes pour les pates"
- "Jarvis, de quoi on avait parle hier a propos de mon voyage ?"
- any general question (knowledge, math, recipe ideas...)

## Adding a device

1. Get its id from the Tuya IoT platform (or the Smart Life app).
2. Discover its command codes:
   `python scripts/tuya_inspect.py <device_id>`
3. Add an entry in `config/devices.yaml` with its spoken `aliases`.
4. (Optional) Use it in scenes in `config/scenes.yaml`.

No code change needed: the LLM discovers devices and scenes through the
system prompt, and `devices.yaml` / `scenes.yaml` are reloaded at every new
conversation (no restart required).

## Tests

```bash
python -m pytest
```

## Changing the wake word

Edit `wake.phrases` in `config/assistant.yaml`. Tip: Vosk sometimes
mis-transcribes proper nouns; adding close phonetic variants greatly
improves detection.
