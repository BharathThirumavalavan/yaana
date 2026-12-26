import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from yaana.learning import sources
from yaana.memory import store

UNREAD, PART_READ, READ, NOTHING, FAILED = "unread", "part read", "read", "nothing to read", "failed"
TO_READ = (UNREAD, PART_READ, FAILED)
FIELDS = ("chat", "first_at", "last_at", "next_at", "turns_read", "size", "state")


class Paused(Exception):
    pass


def conversations() -> dict[str, dict]:
    with store.database() as db:
        return {row["chat"]: dict(row) for row in db.execute("SELECT * FROM conversations")}


def looked_at(path: Path, size: int, old: dict | None) -> dict:
    turns_read = old["turns_read"] if old else 0
    row = {"chat": sources.id_of(path), "first_at": None, "last_at": None, "next_at": None, "turns_read": turns_read, "size": size}
    try:
        row |= sources.glance(path, turns_read)
    except OSError:
        return {**row, "state": FAILED}
    if row["next_at"]:
        return {**row, "state": PART_READ if turns_read else UNREAD}
    return {**row, "state": READ if old and old["state"] in (READ, PART_READ) else NOTHING}


# only a file whose size changed is opened. A reading that went on meanwhile knows better, so its row is left alone
def look() -> list[dict]:
    known, rows, changed = conversations(), [], []
    for path in sources.session_files():
        try:
            size = path.stat().st_size
        except OSError:
            continue
        old = known.pop(sources.id_of(path), None)
        row = old if old and old["size"] == size else looked_at(path, size, old)
        changed += [row] if row is not old else []
        rows.append({**row, "path": path})
    if changed and store.database_file().is_file():
        with store.database(changes=True) as db:
            db.executemany(f"INSERT INTO conversations ({', '.join(FIELDS)}) VALUES ({', '.join('?' * len(FIELDS))}) ON CONFLICT (chat) DO UPDATE SET "
                           f"{', '.join(f'{part} = excluded.{part}' for part in FIELDS[1:])} WHERE conversations.turns_read = excluded.turns_read",
                           ([row[part] for part in FIELDS] for row in changed))
    return rows + [{**row, "path": None} for row in known.values() if row["state"] == READ]


# oldest first, so that a change of mind is met in the order it happened. What failed before never holds up the rest
def to_read(rows: list[dict]) -> list[dict]:
    return sorted((row for row in rows if row["state"] in TO_READ), key=lambda row: (row["state"] == FAILED, row["next_at"] or ""))


# everything before "up_to" has been read
def progress(rows: list[dict]) -> dict:
    waiting, read = to_read(rows), [row for row in rows if row["state"] == READ]
    dated = [row["next_at"] for row in waiting if row["next_at"] and row["state"] != FAILED]
    last_read = max((row["last_at"] for row in read if row["last_at"]), default=None)
    return {"read": len(read), "total": len(read) + len(waiting), "unread": len(waiting), "from": min(dated, default=None),
            "up_to": min(dated, default=last_read) if read or any(row["turns_read"] for row in waiting) else None}


def has_started() -> bool:
    with store.database() as db:
        return db.execute("SELECT 1 FROM readings").fetchone() is not None


# a reading that was cut off by a crash has no end, so the next one says so
@contextmanager
def a_reading(how: str) -> Iterator[int]:
    with store.database(changes=True) as db:
        db.execute("UPDATE readings SET ended = started, why_ended = 'cut off' WHERE ended IS NULL")
        reading = db.execute("INSERT INTO readings (how, started) VALUES (?, ?)", (how, store.now())).lastrowid
    why = "paused"
    try:
        yield reading
        why = "done"
    except Paused:
        raise
    except store.Problem as problem:
        why = str(problem)
        raise
    except Exception as error:
        why = f"failed: {type(error).__name__}"
        raise
    finally:
        with store.database(changes=True) as db:
            db.execute("UPDATE readings SET ended = ?, why_ended = ? WHERE id = ?", (store.now(), why, reading))


# what was learned and how far it got are one transaction: a stop at any moment keeps both or neither
def save_piece(reading: int, chat: dict, reached: int, is_last: bool, seen: list[dict | None], folder: str | None) -> dict:
    refused = 0
    until = max((turn["when"] for turn in chat["turns"] if turn["place"] <= reached), default=None)
    with store.changing(reading) as (db, events):
        for one in seen:
            refused += not is_saved(db, chat["chat"], one, reading)
        project = store.add_project(db, folder) if folder else None
        db.execute("INSERT OR REPLACE INTO conversations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (chat["chat"], project, chat["first_at"], chat["last_at"], sources.next_moment(chat, reached), reached, chat["size"],
                    READ if is_last else PART_READ, store.now()))
        db.execute("UPDATE readings SET chats = chats + :done, from_date = coalesce(min(from_date, :until), from_date, :until), "
                   "to_date = coalesce(max(to_date, :until), to_date, :until) WHERE id = :reading", {"until": until, "done": is_last, "reading": reading})
    return {"events": events, "refused": refused}


def is_saved(db: sqlite3.Connection, chat: str, seen: dict | None, reading: int) -> bool:
    if not seen or seen["kind"] in store.KINDS and not seen["folder"]:
        return False
    try:
        store.record_seen(db, chat, seen, reading)
    except ValueError as error:
        if str(error).startswith("Not saved"):
            return False
        raise
    return True


def mark_failed(chat: str) -> None:
    with store.database(changes=True) as db:
        db.execute("UPDATE conversations SET state = ? WHERE chat = ?", (FAILED, chat))


def history() -> tuple[list[dict], list[dict]]:
    with store.database() as db:
        events = db.execute("SELECT events.*, memories.text, memories.word, memories.place AS number FROM events JOIN memories ON memories.id = events.memory ORDER BY events.place")
        return [dict(row) for row in events], [dict(row) for row in db.execute("SELECT * FROM readings ORDER BY id")]
