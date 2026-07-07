"""Long-term conversation memory.

Two-level design to save LLM context tokens:
- a light index (one summary + topics per conversation) always injected
  into the system prompt;
- the full transcripts kept in SQLite, reachable on demand through the
  search_memory / read_conversation tools (full-text search via FTS5).
"""

import re
import sqlite3
import threading
from datetime import datetime


class MemoryStore:
    def __init__(self, db_path):
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._lock = threading.Lock()
        self._fts = True
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.OperationalError:
            pass
        self._create_schema()

    def _create_schema(self):
        with self._lock, self._conn as c:
            c.execute(
                """CREATE TABLE IF NOT EXISTS conversations (
                       id INTEGER PRIMARY KEY,
                       started_at TEXT NOT NULL,
                       ended_at TEXT,
                       summary TEXT,
                       topics TEXT
                   )"""
            )
            c.execute(
                """CREATE TABLE IF NOT EXISTS messages (
                       id INTEGER PRIMARY KEY,
                       conversation_id INTEGER NOT NULL REFERENCES conversations(id),
                       role TEXT NOT NULL,
                       content TEXT NOT NULL,
                       created_at TEXT NOT NULL
                   )"""
            )
            try:
                c.execute(
                    """CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
                       USING fts5(content, content='messages', content_rowid='id')"""
                )
            except sqlite3.OperationalError:
                self._fts = False

    # ------------------------------------------------------------------
    # Writing
    # ------------------------------------------------------------------
    def start_conversation(self):
        with self._lock, self._conn as c:
            cur = c.execute(
                "INSERT INTO conversations (started_at) VALUES (?)",
                (datetime.now().isoformat(timespec="seconds"),),
            )
            return cur.lastrowid

    def add_message(self, conversation_id, role, content):
        if not content:
            return
        with self._lock, self._conn as c:
            cur = c.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at)"
                " VALUES (?, ?, ?, ?)",
                (
                    conversation_id,
                    role,
                    content,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            if self._fts:
                c.execute(
                    "INSERT INTO messages_fts (rowid, content) VALUES (?, ?)",
                    (cur.lastrowid, content),
                )

    def end_conversation(self, conversation_id, summary, topics):
        with self._lock, self._conn as c:
            c.execute(
                "UPDATE conversations SET ended_at = ?, summary = ?, topics = ?"
                " WHERE id = ?",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    summary,
                    ", ".join(topics) if isinstance(topics, list) else str(topics),
                    conversation_id,
                ),
            )

    def conversation_count(self):
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]

    def message_count(self, conversation_id):
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            return row[0]

    def delete_conversation(self, conversation_id):
        """Remove an empty conversation (nothing worth remembering)."""
        with self._lock, self._conn as c:
            if self._fts:
                # External-content FTS tables need explicit delete commands.
                rows = c.execute(
                    "SELECT id, content FROM messages WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchall()
                for mid, content in rows:
                    c.execute(
                        "INSERT INTO messages_fts (messages_fts, rowid, content)"
                        " VALUES ('delete', ?, ?)",
                        (mid, content),
                    )
            c.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            c.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    # ------------------------------------------------------------------
    # Reading (index level)
    # ------------------------------------------------------------------
    def recent_summaries(self, limit=8):
        """Latest conversation summaries: the light index for the prompt."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, ended_at, summary FROM conversations"
                " WHERE summary IS NOT NULL AND summary != ''"
                " ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(r[0], (r[1] or "")[:10], r[2]) for r in reversed(rows)]

    # ------------------------------------------------------------------
    # Reading (deep level, used by LLM tools)
    # ------------------------------------------------------------------
    def search(self, query, limit=5, exclude_conversation=None):
        """Search summaries, topics and full messages. Returns readable hits."""
        hits = {}
        exclude = exclude_conversation or -1
        with self._lock:
            # 1) summaries / topics
            like = f"%{query}%"
            for row in self._conn.execute(
                "SELECT id, ended_at, summary FROM conversations"
                " WHERE (summary LIKE ? OR topics LIKE ?) AND id != ?"
                " ORDER BY id DESC LIMIT ?",
                (like, like, exclude, limit),
            ):
                hits[row[0]] = (row[1], row[2], None)

            # 2) full text on messages
            if self._fts:
                try:
                    # Quote each term so FTS operators in user text cannot
                    # break the MATCH expression.
                    terms = [w for w in re.findall(r"\w+", query) if len(w) > 2]
                    fts_query = " OR ".join(f'"{t}"' for t in terms) or f'"{query}"'
                    rows = self._conn.execute(
                        "SELECT m.conversation_id, c.ended_at, c.summary,"
                        "       snippet(messages_fts, 0, '', '', '...', 12)"
                        " FROM messages_fts"
                        " JOIN messages m ON m.id = messages_fts.rowid"
                        " JOIN conversations c ON c.id = m.conversation_id"
                        " WHERE messages_fts MATCH ? AND m.conversation_id != ?"
                        " ORDER BY rank LIMIT ?",
                        (fts_query, exclude, limit),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
            else:
                rows = self._conn.execute(
                    "SELECT m.conversation_id, c.ended_at, c.summary,"
                    "       substr(m.content, 1, 120)"
                    " FROM messages m JOIN conversations c ON c.id = m.conversation_id"
                    " WHERE m.content LIKE ? AND m.conversation_id != ?"
                    " ORDER BY m.id DESC LIMIT ?",
                    (like, exclude, limit),
                ).fetchall()

            for conv_id, ended_at, summary, excerpt in rows:
                if conv_id not in hits:
                    hits[conv_id] = (ended_at, summary, excerpt)

        if not hits:
            return "Aucune conversation trouvee pour cette recherche."

        lines = []
        for conv_id, (ended_at, summary, excerpt) in sorted(hits.items(), reverse=True)[:limit]:
            line = f"[conversation {conv_id}, {(ended_at or '?')[:10]}]"
            if summary:
                line += f" resume : {summary}"
            if excerpt:
                line += f" | extrait : ...{excerpt}..."
            lines.append(line)
        return "\n".join(lines)

    def read_conversation(self, conversation_id, max_chars=4000):
        """Full transcript of one conversation (truncated for context safety)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content, created_at FROM messages"
                " WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
        if not rows:
            return f"Conversation {conversation_id} introuvable ou vide."
        lines = [f"{r[2]} {r[0]}: {r[1]}" for r in rows]
        transcript = "\n".join(lines)
        if len(transcript) > max_chars:
            transcript = transcript[-max_chars:]
            transcript = "(...tronque...)\n" + transcript
        return transcript

    def transcript_for_summary(self, conversation_id, max_chars=8000):
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content FROM messages"
                " WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
        text = "\n".join(f"{r[0]}: {r[1]}" for r in rows)
        return text[-max_chars:]

    def close(self):
        with self._lock:
            self._conn.close()
