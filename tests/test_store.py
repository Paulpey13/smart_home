import pytest

from assistant.memory.store import MemoryStore


@pytest.fixture
def store():
    s = MemoryStore(":memory:")
    yield s
    s.close()


def test_search_finds_summary_and_messages(store):
    conv = store.start_conversation()
    store.add_message(conv, "user", "on part en voyage au japon en octobre")
    store.end_conversation(conv, "Voyage au Japon prevu.", ["japon", "voyage"])
    result = store.search("japon")
    assert f"conversation {conv}" in result


def test_search_excludes_active_conversation(store):
    old = store.start_conversation()
    store.add_message(old, "user", "parlons du japon")
    store.end_conversation(old, "Le Japon.", ["japon"])
    active = store.start_conversation()
    store.add_message(active, "user", "tu te souviens du japon ?")
    result = store.search("japon", exclude_conversation=active)
    assert f"conversation {old}" in result
    assert f"conversation {active}" not in result


def test_search_survives_fts_operators(store):
    conv = store.start_conversation()
    store.add_message(conv, "user", "le japon c'est bien")
    store.end_conversation(conv, "Japon.", [])
    # Must not raise even with hostile FTS syntax in the query.
    store.search('japon "OR" AND( NEAR')


def test_delete_empty_conversation(store):
    conv = store.start_conversation()
    store.delete_conversation(conv)
    assert store.conversation_count() == 0


def test_read_conversation(store):
    conv = store.start_conversation()
    store.add_message(conv, "user", "bonjour")
    store.add_message(conv, "assistant", "salut")
    transcript = store.read_conversation(conv)
    assert "bonjour" in transcript and "salut" in transcript


def test_recent_summaries_order(store):
    for i in range(3):
        conv = store.start_conversation()
        store.add_message(conv, "user", f"sujet {i}")
        store.end_conversation(conv, f"Resume {i}.", [])
    summaries = store.recent_summaries(2)
    assert len(summaries) == 2
    assert summaries[-1][2] == "Resume 2."
