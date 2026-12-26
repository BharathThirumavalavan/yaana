from collections.abc import Callable
from datetime import date
from pathlib import Path

from yaana.files import damaged, home, move_over, read_file
from yaana.memory import check

# Yaana kept JSON files before it had a database. They are read once and then put away as a backup
ANSWERS = ("right", "sometimes", "wrong")
KINDS = ("goal", "limit", "decision", "state")
MOST_CHATS = 1000


def is_text(value: object) -> bool:
    return isinstance(value, str)


def is_number(value: object) -> bool:
    return isinstance(value, int)


def is_date(value: object) -> bool:
    try:
        return date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def is_texts(value: object) -> bool:
    return isinstance(value, list) and all(map(is_text, value))


def is_topics(value: object) -> bool:
    return value is None or is_texts(value)


STATEMENT = {"id": is_text, "text": is_text, "when": is_text, "except": is_text, "basis": is_text, "chats": is_number,
             "first": is_date, "last": is_date, "answer": lambda value: value in ("waiting", *ANSWERS), "topics": is_topics}
WORD = {"id": is_text, "word": is_text, "meanings": is_texts, "picked": lambda value: value is None or is_number(value), "chats": is_number,
        "first": is_date, "last": is_date, "answer": lambda value: value in ("waiting", "right", "wrong"), "topics": is_topics}
FACT = {"id": is_text, "kind": lambda value: value in KINDS, "text": is_text, "said_on": is_date, "topics": is_topics}


def rows_of(name: str, rows: str, fields: dict[str, Callable[[object], bool]]) -> list[dict]:
    path = home() / name
    kept = read_file(path)
    if kept is None:
        return []
    found = kept.get(rows)
    if not isinstance(found, list) or not all(isinstance(row, dict) and all(fits(row.get(part)) for part, fits in fields.items()) for row in found):
        raise damaged(path)
    for row in found:
        if "chats" in row:
            row["chats"] = min(max(row["chats"], 1), MOST_CHATS)
        for part, value in row.items():
            row[part] = check.one_line(value) if is_text(value) else [check.one_line(text) for text in value] if is_texts(value) else value
    return found


# an older Yaana let an assistant write "said" itself, so without the user's answer it is only a claim
def statements() -> list[dict]:
    return [{**row, "kind": "preference", "basis": "said" if row["basis"] == "said" and row["answer"] != "waiting" else "shown",
             "is_claimed": row["basis"] == "said" and row["answer"] == "waiting", "answer": None if row["answer"] == "waiting" else row["answer"]}
            for row in rows_of("about-you.json", "statements", STATEMENT)]


# each meaning becomes a memory of its own, and the word's id stays with the meaning that was picked
def words() -> list[dict]:
    found = []
    for row in rows_of("words.json", "words", WORD):
        for place, meaning in enumerate(row["meanings"]):
            answer = {"waiting": None, "wrong": "wrong", "right": "right" if place == row["picked"] else None}[row["answer"]]
            found.append({**row, "kind": "word", "text": meaning, "basis": "hinted", "answer": answer,
                          "id": row["id"] if place == (row["picked"] or 0) else f"{row['id']}-{place}"})
    return found


# a fact that was replaced comes first, so that the newer one of the same day counts as newer
def projects() -> list[dict]:
    found = []
    for path in sorted((home() / "projects").glob("*.json")):
        name = f"projects/{path.name}"
        facts = [{**row, "basis": "hinted" if row.get("waiting") else "said", "answer": None, "chats": 1, "first": row["said_on"], "last": row["said_on"]} for row in rows_of(name, "facts", FACT)]
        title = (read_file(path) or {}).get("name")
        found.append({"key": path.stem, "name": check.one_line(title) if is_text(title) else path.stem,
                      "facts": sorted(facts, key=lambda row: not row.get("replaced_by"))})
    return found


def chats_read() -> dict[str, dict]:
    kept = read_file(home() / "read.json") or {}
    return {name: row for name, row in kept.items() if isinstance(row, dict) and is_number(row.get("read")) and is_number(row.get("size"))}


def all_files() -> list[Path]:
    return [home() / "about-you.json", home() / "words.json", home() / "read.json", *(home() / "projects").glob("*.json")]


def backup_folder() -> Path:
    return home() / "before-database"


def put_away_files() -> list[Path]:
    return [path for path in backup_folder().rglob("*.json*") if path.is_file()]


def put_away() -> None:
    for path in all_files():
        if path.is_file():
            kept = backup_folder() / path.relative_to(home())
            kept.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            number = 1
            while kept.exists():
                number, kept = number + 1, kept.with_name(f"{path.name}.{number}")
            move_over(path, kept)
