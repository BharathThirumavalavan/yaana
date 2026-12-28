import sqlite3
from contextlib import closing
from pathlib import Path

VERSION = 3
# memories in one "rivals" group cannot all be true: meanings of one word, or a statement and what replaced it
FIRST_TABLES = """
CREATE TABLE projects (key TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE memories (place INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, project TEXT REFERENCES projects,
    word TEXT NOT NULL, text TEXT NOT NULL, held_when TEXT NOT NULL, held_except TEXT NOT NULL, rivals TEXT NOT NULL,
    answer TEXT, answered_at TEXT, skipped_at_chats INTEGER NOT NULL DEFAULT 0);
CREATE TABLE sightings (place INTEGER PRIMARY KEY, memory TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE, chat TEXT NOT NULL,
    said_at TEXT NOT NULL, basis TEXT NOT NULL, UNIQUE (memory, chat));
CREATE TABLE topics (memory TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE, name TEXT NOT NULL, UNIQUE (memory, name));
CREATE TABLE conversations (chat TEXT PRIMARY KEY, read INTEGER NOT NULL, size INTEGER NOT NULL)
"""
# "turns_read" is the checkpoint inside a conversation, and "next_at" is the date of the first turn after it
HISTORY_TABLES = """
CREATE TABLE readings (id INTEGER PRIMARY KEY, how TEXT NOT NULL, started TEXT NOT NULL, ended TEXT, from_date TEXT, to_date TEXT,
    chats INTEGER NOT NULL DEFAULT 0, why_ended TEXT);
CREATE TABLE events (place INTEGER PRIMARY KEY, memory TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE, at TEXT NOT NULL,
    what TEXT NOT NULL, reading INTEGER REFERENCES readings);
ALTER TABLE sightings ADD COLUMN reading INTEGER REFERENCES readings;
ALTER TABLE conversations RENAME TO first_conversations;
CREATE TABLE conversations (chat TEXT PRIMARY KEY, project TEXT REFERENCES projects, first_at TEXT, last_at TEXT, next_at TEXT,
    turns_read INTEGER NOT NULL, size INTEGER NOT NULL, state TEXT NOT NULL, read_at TEXT);
INSERT INTO conversations (chat, turns_read, size, state)
    SELECT chat, read, size, CASE WHEN size < 0 THEN 'part read' ELSE 'read' END FROM first_conversations;
DROP TABLE first_conversations
"""
# "days" is what makes a fact: each day a memory showed, and in which project. "part_of" joins a project to another one
FACT_TABLES = """
ALTER TABLE projects ADD COLUMN part_of TEXT REFERENCES projects;
CREATE TABLE days (memory TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE, project TEXT NOT NULL, day TEXT NOT NULL,
    UNIQUE (memory, project, day));
INSERT OR IGNORE INTO days SELECT sightings.memory, coalesce(memories.project, conversations.project, ''), substr(said_at, 1, 10)
    FROM sightings JOIN memories ON memories.id = sightings.memory LEFT JOIN conversations ON conversations.chat = sightings.chat
    WHERE sightings.chat NOT LIKE 'live:%';
UPDATE memories SET kind = 'want' WHERE kind = 'preference';
UPDATE memories SET kind = 'action' WHERE kind = 'way of working'
"""
KNOWN_HISTORY = """
INSERT INTO events (memory, at, what) SELECT memory, min(said_at), 'first seen' FROM sightings GROUP BY memory ORDER BY min(said_at);
INSERT INTO events (memory, at, what)
    SELECT id, answered_at, CASE answer WHEN 'wrong' THEN 'marked wrong' ELSE 'answered ' || answer END FROM memories WHERE answer IS NOT NULL
"""


# executescript would end the transaction, and a half made change must never stay
def run_all(db: sqlite3.Connection, script: str) -> None:
    for statement in script.split(";"):
        db.execute(statement)


def make_tables(db: sqlite3.Connection) -> None:
    run_all(db, FIRST_TABLES)
    run_all(db, HISTORY_TABLES)
    run_all(db, FACT_TABLES)


def version_of(path: Path) -> int | None:
    try:
        with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=4)) as db:
            return db.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error:
        return None


def backup_of(path: Path, version: int = VERSION) -> Path:
    return path.with_name(f"yaana-before-version-{version}.db")


def is_older(path: Path) -> bool:
    return version_of(path) in range(1, VERSION)


def upgrade(path: Path) -> None:
    if not is_older(path):
        return
    version = version_of(path)
    with closing(sqlite3.connect(path, isolation_level=None, timeout=30)) as db:
        with closing(sqlite3.connect(backup_of(path))) as copy:
            db.backup(copy)
        db.execute("BEGIN IMMEDIATE")
        if version == 1:
            run_all(db, HISTORY_TABLES)
            run_all(db, KNOWN_HISTORY)
        run_all(db, FACT_TABLES)
        db.execute(f"PRAGMA user_version = {VERSION}")
        db.execute("COMMIT")
