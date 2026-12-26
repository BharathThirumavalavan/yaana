import json
import os
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import BinaryIO

import check
import store
from store import Problem

SOURCE = "claude-code"
LONGEST_LINE = 64 * 1024 * 1024
ASSISTANT_LETTERS = 4000

OPENING_TAG = re.compile(r"<([A-Za-z][\w-]*)(?:\s[^<>]*)?>")
UNBROKEN = re.compile(r"[!-~]{200,}")
COMMAND_WORDS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
FENCED = re.compile(r"^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)", re.S | re.M)
KEY_BLOCK = re.compile(r"-----BEGIN [A-Z ]*KEY.*?(?:-----END [A-Z ]*KEY-----|\Z)", re.S)
PASTED_LINE = re.compile(
    r"\s*(?:>|\||[│├└┌╭╰]|[$#%] \w|PS [A-Z]:|[\w.-]+@[\w.-]+[:~ ].*[$#]"
    r"|\[?\d{4}-\d\d-\d\d[T ]\d\d:\d\d|\[?\d\d:\d\d:\d\d|\[?(?:TRACE|DEBUG|INFO|WARN|WARNING|ERROR|FATAL)\b[\]: ]"
    r"|Traceback \(|File \"|at \S+ ?\(|[\w.]*(?:Error|Exception): |npm ERR!|diff --git|@@ |[{}\[\]();,]+\s*$|\"[\w-]+\": )")


def words_in(content: object) -> str:
    if isinstance(content, str):
        return content
    parts = content if isinstance(content, list) else []
    texts = [part.get("text") for part in parts if isinstance(part, dict) and part.get("type") == "text"]
    return "\n".join(text for text in texts if isinstance(text, str))


def tagged_parts_removed(text: str) -> str:
    kept, place, never_closed = [], 0, set()
    for tag in OPENING_TAG.finditer(text):
        if tag.start() < place or tag[1] in never_closed:
            continue
        closing = f"</{tag[1]}>"
        end = text.find(closing, tag.end())
        if end < 0:
            never_closed.add(tag[1])
            continue
        kept.append(text[place:tag.start()])
        place = end + len(closing)
    return "".join(kept) + text[place:]


def pasted_lines_removed(text: str) -> str:
    kept = []
    for block in re.split(r"\n\s*\n", text):
        lines = block.splitlines()
        typed = [line for line in lines if not PASTED_LINE.match(line)]
        mostly_pasted = len(lines) > 2 and len(typed) * 2 <= len(lines)
        if typed and not mostly_pasted:
            kept.append("\n".join(typed))
    return "\n\n".join(kept)


def private_parts_removed(text: str) -> str:
    text = UNBROKEN.sub("[removed]", KEY_BLOCK.sub("[removed]", check.as_seen(text)))
    for _, pattern in check.PATTERNS:
        text = re.sub(pattern + r"\S*", "[removed]", text)
    for name in check.names_of_this_computer():
        text = re.sub(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", "[removed]", text)
    return check.LONG_NUMBER.sub("[removed]", text)


def cleaned(text: str) -> str:
    text = COMMAND_WORDS.sub(r"\1", text.replace("\r\n", "\n"))
    text = FENCED.sub("", tagged_parts_removed(text))
    return private_parts_removed(pasted_lines_removed(text)).strip()


def moment_of(value: object, otherwise: str) -> str:
    try:
        return datetime.fromisoformat(value).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError, OSError):
        return otherwise


def file_day(path: Path) -> str:
    return date.fromtimestamp(path.stat().st_mtime).isoformat()


class Chat:
    def __init__(self, name: str) -> None:
        self.id, self.moment = f"{SOURCE}:{name}", date.today().isoformat()
        self.folder: str | None = None
        self.size = self.damaged = 0
        self.turns: list[dict] = []

    def add(self, who: str, text: str, when: object = None) -> None:
        self.moment = moment_of(when, self.moment)
        if text.strip():
            self.turns.append({"who": who, "text": text if who == "user" else text[:ASSISTANT_LETTERS], "when": self.moment})

    # shortcut: turns are counted, so a chat edited to the same length counts as read; keep message ids if that matters
    def after(self, start: int) -> dict:
        new = [{**turn, "text": cleaned(turn["text"]), "place": place} for place, turn in enumerate(self.turns[start:], start + 1)]
        return {"chat": self.id, "source": SOURCE, "folder": self.folder, "when": self.moment[:10],
                "turns": [turn for turn in new if turn["text"]], "position": len(self.turns), "damaged": self.damaged, "size": self.size}


def records(file: BinaryIO, chat: Chat) -> Iterator[dict]:
    while line := file.readline(LONGEST_LINE):
        whole = line.endswith(b"\n")
        if not whole and len(line) == LONGEST_LINE:
            chat.damaged += 1
            while line and not line.endswith(b"\n"):
                line = file.readline(LONGEST_LINE)
            continue
        try:
            record = json.loads(line) if line.strip() else {}
        except (ValueError, RecursionError):
            # the last line of a chat still going on may be half written
            chat.damaged += whole
            continue
        if isinstance(record, dict):
            yield record


def part_of(record: dict, name: str) -> dict:
    value = record.get(name)
    return value if isinstance(value, dict) else {}


def typed_in_claude(record: dict) -> bool:
    marks = ("isMeta", "isSidechain", "isCompactSummary", "toolUseResult", "forkedFrom")
    origins = (part_of(record, "origin").get("kind"), record.get("turnOrigin"))
    return (not any(record.get(mark) for mark in marks) and all(origin in (None, "human") for origin in origins)
            and record.get("promptSource") in (None, "typed") and not str(record.get("entrypoint")).startswith("sdk"))


def read_claude(file: BinaryIO, chat: Chat) -> None:
    for record in records(file, chat):
        kind, when = record.get("type"), record.get("timestamp")
        if record.get("isSidechain") or record.get("forkedFrom"):
            continue
        if isinstance(record.get("cwd"), str):
            chat.folder = chat.folder or record["cwd"]
        waiting = part_of(record, "attachment")
        if kind == "user" and typed_in_claude(record):
            text = words_in(part_of(record, "message").get("content"))
            if not text.startswith(("[Request interrupted", "Caveat: ")):
                chat.add("user", text, when)
        elif kind == "assistant":
            chat.add("assistant", words_in(part_of(record, "message").get("content")), when)
        elif waiting.get("type") == "queued_command" and waiting.get("commandMode") == "prompt" and typed_in_claude(waiting):
            chat.add("user", words_in(waiting.get("prompt")), when)


def sessions_folder() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


# sub-agent chats lie one folder deeper, so they are never listed
def session_files() -> list[Path]:
    return list(sessions_folder().glob("*/*.jsonl"))


# what was read is remembered as turns and a file size, never as text
def unread_files(known: dict[str, dict]) -> list[Path]:
    unread = []
    for path in session_files():
        try:
            now = path.stat()
        except FileNotFoundError:
            continue
        if known.get(f"{SOURCE}:{path.stem}", {}).get("size") != now.st_size:
            unread.append((now.st_mtime, path))
    return [path for _, path in sorted(unread, reverse=True)]


def find() -> list[dict]:
    chats = len(session_files())
    return [{"id": SOURCE, "label": "Claude Code", "where": str(sessions_folder()), "chats": chats,
             "unread": len(unread_files(store.chats_read()))}] if chats else []


# "known" is what store.chats_read() gives. The newest chats come first
def read(source: str, known: dict[str, dict]) -> Iterator[dict]:
    if source != SOURCE:
        raise Problem("Brain reads only Claude Code conversations for now.")
    for path in unread_files(known):
        chat = Chat(path.stem)
        try:
            chat.moment, chat.size = file_day(path), path.stat().st_size
            with path.open("rb") as file:
                read_claude(file, chat)
        except OSError:
            chat.damaged += 1
        yield chat.after(known.get(chat.id, {}).get("read", 0))
