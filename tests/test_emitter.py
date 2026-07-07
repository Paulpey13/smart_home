from assistant.audio.speaker import split_sentences
from assistant.brain.mistral_client import SentenceEmitter


def test_streaming_sentences_keep_spacing():
    out = []
    emitter = SentenceEmitter(out.append, min_chars=20)
    for piece in ["Bonjour Paul. ", "La lampe", " est allumee. Il est ", "18h30. OK."]:
        emitter.feed(piece)
    emitter.flush()
    assert out[0].startswith("Bonjour Paul. La lampe est allumee.")
    assert "18h30" in emitter.text


def test_flush_emits_remainder():
    out = []
    emitter = SentenceEmitter(out.append, min_chars=10)
    emitter.feed("Une seule phrase sans ponctuation finale")
    assert out == []
    emitter.flush()
    assert out == ["Une seule phrase sans ponctuation finale"]


def test_split_sentences_merges_short_ones():
    chunks = split_sentences("Oui. Voila qui est fait, monsieur. Autre chose ?")
    assert chunks == ["Oui. Voila qui est fait, monsieur. Autre chose ?"]


def test_split_sentences_separates_long_ones():
    text = (
        "Voici une premiere phrase suffisamment longue pour un chunk. "
        "Et une deuxieme phrase egalement assez longue pour un chunk."
    )
    chunks = split_sentences(text)
    assert len(chunks) == 2
