import json
import os
import sqlite3
import tempfile
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

WAIT_SECONDS = 30
MOVE_PAUSES = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8)


class Problem(ValueError):
    pass


def home() -> Path:
    return Path(os.environ.get("YAANA_HOME") or Path.home() / ".yaana")


# SQLite's file lock works the same on every system and is let go when a program dies
@contextmanager
def one_at_a_time(name: str = "lock.db", wait: float = WAIT_SECONDS) -> Iterator[None]:
    try:
        home().mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = sqlite3.connect(home() / name, timeout=wait)
    except (OSError, sqlite3.Error) as error:
        raise Problem(f"Nothing could be read or saved in {home()}: {error}.") from error
    with closing(lock):
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.Error as error:
            raise Problem(f"Nothing could be read or saved in {home()}, because another Yaana is using it: {error}.") from error
        yield


def read_file(path: Path) -> dict | None:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        kept = None
    if not isinstance(kept, dict):
        raise damaged(path)
    return kept


def damaged(path: Path) -> Problem:
    return Problem(f"The file {path} is damaged. Yaana left it as it is. Repair it, or move it away to start again.")


def write(path: Path, content: dict) -> None:
    write_text(path, json.dumps(content, ensure_ascii=False, indent=2))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with open(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        move_over(Path(name), path)
    finally:
        Path(name).unlink(missing_ok=True)


def move_over(new: Path, path: Path) -> None:
    # Windows refuses for a moment while a virus scanner or another program has the file open
    for pause in MOVE_PAUSES:
        try:
            new.replace(path)
            return
        except PermissionError:
            time.sleep(pause)
    new.replace(path)
