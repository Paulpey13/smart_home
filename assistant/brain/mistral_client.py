"""Mistral SDK wrapper: streaming chat with tools, STT, TTS, summaries.

chat_stream() streams the LLM answer and emits complete sentences to a
callback as soon as they are formed, so TTS/playback can start while the
model is still generating. Falls back to a non-streaming call if the
streaming API fails.
"""

import contextlib
import json
import re

try:
    from mistralai import Mistral
except ImportError:
    from mistralai.client import Mistral

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


class SentenceEmitter:
    """Buffers streamed text and emits complete sentences to a callback."""

    def __init__(self, callback, min_chars=40):
        self.callback = callback
        self.min_chars = min_chars
        self.buffer = ""
        self.full = []

    def feed(self, text):
        if not text:
            return
        self.buffer += text
        parts = _SENTENCE_END.split(self.buffer)
        if len(parts) <= 1:
            return
        complete, self.buffer = parts[:-1], parts[-1]
        pending = ""
        for sentence in complete:
            pending = f"{pending} {sentence}".strip()
            if len(pending) >= self.min_chars:
                self._emit(pending)
                pending = ""
        if pending:
            # Too short to synthesize alone: keep waiting for more text.
            # Keep a trailing space so the next feed does not glue words.
            self.buffer = f"{pending} {self.buffer}"

    def flush(self):
        text = self.buffer.strip()
        self.buffer = ""
        if text:
            self._emit(text)

    def _emit(self, text):
        self.full.append(text)
        self.callback(text)

    @property
    def text(self):
        return " ".join(self.full)


class Brain:
    def __init__(self, api_key, models):
        self.client = Mistral(api_key=api_key)
        self.llm_model = models.get("llm", "mistral-large-latest")
        self.llm_light_model = models.get("llm_light", "mistral-small-latest")
        self.stt_model = models.get("stt", "voxtral-mini-latest")
        self.tts_model = models.get("tts", "voxtral-mini-tts-2603")
        self._stream_broken = False

    # ------------------------------------------------------------------
    # Speech to text (from memory, no temp file)
    # ------------------------------------------------------------------
    def transcribe(self, wav_bytes):
        result = self.client.audio.transcriptions.complete(
            model=self.stt_model,
            file={"content": wav_bytes, "file_name": "audio.wav"},
        )
        return result.text.strip()

    # ------------------------------------------------------------------
    # Chat with tool loop, streamed
    # ------------------------------------------------------------------
    def chat_stream(self, system_prompt, history, toolbox, on_sentence, max_tool_rounds=4):
        """Run the LLM with tools; emit sentences to on_sentence as they form.

        history is mutated in place. Returns the full spoken text.
        """
        emitter = SentenceEmitter(on_sentence)

        for _ in range(max_tool_rounds):
            messages = [{"role": "system", "content": system_prompt}, *history]
            content, tool_calls = self._one_round(messages, toolbox.schemas(), emitter)

            if not tool_calls:
                emitter.flush()
                # History records this round's text only (earlier rounds are
                # already in their own assistant messages); memory gets the
                # full spoken text via the return value.
                history.append({"role": "assistant", "content": content or emitter.text})
                return emitter.text or content

            history.append(
                {"role": "assistant", "content": content or "", "tool_calls": tool_calls}
            )
            for tc in tool_calls:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = toolbox.execute(name, args)
                print(f"  [outil] {name}({args}) -> {result}")
                history.append(
                    {
                        "role": "tool",
                        "name": name,
                        "content": result,
                        "tool_call_id": tc["id"],
                    }
                )

        emitter.flush()
        fallback = "Je n'ai pas reussi a terminer cette action, desole."
        emitter.feed(fallback + " ")
        emitter.flush()
        return emitter.text

    def _one_round(self, messages, tools, emitter):
        """One LLM call. Returns (content, tool_calls as list of dicts)."""
        if not self._stream_broken:
            try:
                return self._stream_round(messages, tools, emitter)
            except Exception as e:
                # Streaming not supported or failed mid-flight: degrade once,
                # then stick to the non-streaming path for this process.
                self._stream_broken = True
                print(f"  (streaming LLM indisponible, bascule en mode direct : {e})")
        return self._complete_round(messages, tools, emitter)

    def _stream_round(self, messages, tools, emitter):
        content_parts = []
        tool_calls = {}

        stream = self.client.chat.stream(
            model=self.llm_model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )
        ctx = stream if hasattr(stream, "__enter__") else contextlib.nullcontext(stream)
        with ctx as events:
            for event in events:
                chunk = getattr(event, "data", event)
                choices = getattr(chunk, "choices", None)
                if not choices:
                    continue
                delta = choices[0].delta

                text = self._delta_text(delta)
                if text:
                    content_parts.append(text)
                    emitter.feed(text)

                for tc in getattr(delta, "tool_calls", None) or []:
                    index = getattr(tc, "index", None) or 0
                    entry = tool_calls.setdefault(
                        index, {"id": "", "name": "", "arguments": ""}
                    )
                    if getattr(tc, "id", None):
                        entry["id"] = tc.id
                    fn = getattr(tc, "function", None)
                    if fn is not None:
                        if getattr(fn, "name", None):
                            entry["name"] = fn.name
                        if getattr(fn, "arguments", None):
                            args = fn.arguments
                            entry["arguments"] += (
                                args if isinstance(args, str) else json.dumps(args)
                            )

        calls = [
            {
                "id": entry["id"] or f"call{index}0000"[:9],
                "type": "function",
                "function": {
                    "name": entry["name"],
                    "arguments": entry["arguments"] or "{}",
                },
            }
            for index, entry in sorted(tool_calls.items())
        ]
        return "".join(content_parts), calls

    def _complete_round(self, messages, tools, emitter):
        response = self.client.chat.complete(
            model=self.llm_model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )
        msg = response.choices[0].message
        content = self._delta_text(msg) or ""
        if content:
            emitter.feed(content + " ")
        calls = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments
                    if isinstance(tc.function.arguments, str)
                    else json.dumps(tc.function.arguments),
                },
            }
            for tc in (msg.tool_calls or [])
        ]
        return content, calls

    @staticmethod
    def _delta_text(delta):
        """Normalize delta/message content to plain text."""
        content = getattr(delta, "content", None)
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                getattr(part, "text", "") or (part.get("text", "") if isinstance(part, dict) else "")
                for part in content
            )
        return str(content)

    # ------------------------------------------------------------------
    # Conversation summary (cheap model) for long-term memory
    # ------------------------------------------------------------------
    def summarize_conversation(self, transcript):
        prompt = (
            "Voici la transcription d'une conversation entre un utilisateur et son "
            "assistant vocal domotique. Resume-la pour la memoire long terme de "
            "l'assistant.\n\n"
            "Reponds UNIQUEMENT avec un objet JSON de la forme :\n"
            '{"summary": "resume en 2-3 phrases (sujets, decisions, infos sur '
            "l'utilisateur)\", \"topics\": [\"3 a 8 mots-cles\"]}\n\n"
            f"Conversation :\n{transcript}"
        )
        response = self.client.chat.complete(
            model=self.llm_light_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        try:
            data = json.loads(response.choices[0].message.content)
            return data.get("summary", ""), data.get("topics", [])
        except (json.JSONDecodeError, AttributeError):
            return response.choices[0].message.content or "", []

    # ------------------------------------------------------------------
    # Text to speech
    # ------------------------------------------------------------------
    def tts(self, text, voice_id=None):
        kwargs = {"model": self.tts_model, "input": text, "response_format": "mp3"}
        if voice_id:
            kwargs["voice_id"] = voice_id
        response = self.client.audio.speech.complete(**kwargs)
        return response.audio_data
