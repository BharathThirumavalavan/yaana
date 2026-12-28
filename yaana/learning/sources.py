import bisect
import json
import os
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import BinaryIO

from yaana.memory import check

SOURCE = "claude-code"
LONGEST_LINE = 64 * 1024 * 1024
ASSISTANT_LETTERS = 4000

OPENING_TAG = re.compile(r"<([A-Za-z][\w-]*)(\s[^<>]*)?>")
CLOSING_TAG = re.compile(r"</([A-Za-z][\w-]*(?:\s[^<>]*)?)>")
UNBROKEN = re.compile(r"[!-~]{200,}")
COMMAND_WORDS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
FENCED = re.compile(r"^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)", re.S | re.M)
# programs that run several sessions type into them. They mark what the user wrote; the rest comes from a program or another session
MARKED_AS_THE_USERS = re.compile(r"\s*\[from the user\b[^\]]*\]\s*")
FROM_A_PROGRAM = re.compile(r"\s*(?:\[(?:from|group|reply timer)\b[^\]]*\]|You were restarted\. (?:Read|Your folder) "
                            r"|You are [\w-]+(?: \w+)?,? (?:the|a|of the) [^\n.]{0,80}\b(?:task|issue) [\w-]+\. Your )")
# what ai_sloth puts around the user's words, and the messages it writes itself when the user presses a button
ADDED_BY_AI_SLOTH = re.compile(r"\A(?:(?:I changed this session's goal|My goal for this session) \(saved as [^\n]*\):\n|About your assumption \"[^\n]*?\": )"
                               r"|(?:\n(?:Working mode: |Reply length: |\[words from ai_sloth\]|Word: |\[attached by the user, open each )[^\n]*)+\s*\Z")
WRITTEN_BY_AI_SLOTH = re.compile(r"I skipped the Goal card: |Hand off now: write your handoff file |Read this handoff in full: "
                                 r"|I am ending this chat\. Write your handoff file |fix review comment |\{\"kind\": \"comments\"")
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


# Claude Code closes pasted text with the same id it opened it with, so a plain closing tag inside the paste does not end it
def tagged_parts_removed(text: str) -> str:
    closings: dict[str, list[tuple[int, int]]] = {}
    for tag in CLOSING_TAG.finditer(text):
        closings.setdefault(tag[1].rstrip(), []).append(tag.span())
    kept, place = [], 0
    for tag in OPENING_TAG.finditer(text):
        if tag.start() < place:
            continue
        ends = (closing_after(closings.get(name, []), tag.end()) for name in (f"{tag[1]}{tag[2] or ''}".rstrip(), tag[1]))
        end = next((end for end in ends if end), None)
        if end:
            kept.append(text[place:tag.start()])
            place = end
    return "".join(kept) + text[place:]


def closing_after(closings: list[tuple[int, int]], start: int) -> int | None:
    place = bisect.bisect_left(closings, (start, start))
    return closings[place][1] if place < len(closings) else None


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


# what another session typed is kept as the assistant's, so that it explains the user's answer but never counts as their wish
def as_said(turn: dict) -> dict:
    own = MARKED_AS_THE_USERS.sub("", turn["text"], count=1) if turn["who"] == "user" else turn["text"]
    is_marked = own != turn["text"]
    is_the_users = turn["who"] == "user" and not (WRITTEN_BY_AI_SLOTH if is_marked else FROM_A_PROGRAM).match(own)
    own = ADDED_BY_AI_SLOTH.sub("", own) if is_marked else own
    return {**turn, "who": "user" if is_the_users else "assistant", "text": cleaned(own if is_the_users else own[:ASSISTANT_LETTERS])}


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

    def outline(self) -> dict:
        return {"size": self.size, "first_at": self.turns[0]["when"] if self.turns else None, "last_at": self.turns[-1]["when"] if self.turns else None}

    # shortcut: turns are counted, so a chat edited to the same length counts as read; keep message ids if that matters
    def after(self, start: int) -> dict:
        new = [{**as_said(turn), "place": place} for place, turn in enumerate(self.turns[start:], start + 1)]
        return {**self.outline(), "chat": self.id, "folder": self.folder, "turns": [turn for turn in new if turn["text"]],
                "position": len(self.turns), "damaged": self.damaged}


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


# ai_sloth runs Claude Code with a folder of its own
def sessions_folders() -> set[Path]:
    return {Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects", Path.home() / ".config/ai_sloth/claude/projects"}


# sub-agent chats lie one folder deeper, so they are never listed
def session_files() -> list[Path]:
    return [path for folder in sorted(sessions_folders()) for path in folder.glob("*/*.jsonl")]


def id_of(path: Path) -> str:
    return f"{SOURCE}:{path.stem}"


def opened(path: Path) -> Chat:
    chat = Chat(path.stem)
    chat.moment, chat.size = file_day(path), path.stat().st_size
    with path.open("rb") as file:
        read_claude(file, chat)
    return chat


# the turns after "start". A file that cannot be opened raises OSError
def load(path: Path, start: int = 0) -> dict:
    return opened(path).after(start)


# cleaning is slow, so this stops at the first unread message of the user that has words left. "next_at" is its date, or None
def glance(path: Path, start: int) -> dict:
    chat = opened(path)
    return {**chat.outline(), "next_at": next((said["when"] for turn in chat.turns[start:] if turn["who"] == "user"
                                               for said in [as_said(turn)] if said["who"] == "user" and said["text"]), None)}


def next_moment(chat: dict, reached: int) -> str | None:
    return next((turn["when"] for turn in chat["turns"] if turn["who"] == "user" and turn["place"] > reached), None)
