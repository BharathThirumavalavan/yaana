from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from yaana.learning import confirm, extract, journal, sources
from yaana.memory import store
from yaana.memory.store import Problem

AT_ONCE = 3
BAD_REPLIES_ALLOWED = 3


class Part(NamedTuple):
    row: dict
    chat: dict | None
    folder: str | None = None
    piece: list[dict] = []
    reached: int = 0
    is_last: bool = True


def ignore(*step: object) -> None:
    return


# a file that cannot be opened is a part without a chat, so that it fails in its turn. The rest of a failed chat is left out
def parts(waiting: list[dict], failed: set[str]) -> Iterator[Part]:
    for row in waiting:
        try:
            chat = sources.load(row["path"], row["turns_read"])
        except OSError:
            yield Part(row, None)
            continue
        folder = chat["folder"] if chat["folder"] and Path(chat["folder"]).is_dir() else None
        pieces = list(extract.pieces(chat))
        for number, (piece, reached) in enumerate(pieces, 1):
            if row["chat"] in failed:
                break
            yield Part(row, chat, folder, piece, reached, number == len(pieces))


def seen_in(part: Part) -> tuple[list[dict | None], int]:
    if part.chat is None:
        raise extract.BadReply
    return extract.seen_in(part.piece, part.folder) if any(message["who"] == "user" for message in part.piece) else ([], 0)


# several parts are asked about at once, but they come out oldest first, so that they are saved in the order they happened.
# "before" gets the oldest one going on. It comes before a part is sent, so that nothing is sent after a pause
def asked(waiting: Iterator[Part], pool: ThreadPoolExecutor, before: Callable[[dict], object]) -> Iterator[tuple[Part, Future]]:
    going = deque()
    for part in waiting:
        before(going[0][0].row if going else part.row)
        going.append((part, pool.submit(seen_in, part)))
        if len(going) == AT_ONCE:
            yield going.popleft()
    while going:
        before(going[0][0].row)
        yield going.popleft()


# "on_step" gets how many are read, of how many, and the date it is at. "on_read" gets the date and what happened to the memories.
# Either may raise journal.Paused. "how" says who started it, so that something else than a person can be told apart
def run(how: str, on_step: Callable[[int, int, str | None], object] = ignore, on_read: Callable[[str | None, list[dict]], object] = ignore) -> dict:
    result = {"chats": 0, "refused": 0, "left": 0, "problem": ""}
    damaged = failed_in_a_row = 0
    failed, events, said = set(), [], []
    with store.only_reader():
        try:
            with journal.a_reading(how) as reading, ThreadPoolExecutor(AT_ONCE) as pool:
                rows = journal.look()
                waiting, state = journal.to_read(rows), journal.progress(rows)
                result["left"] = len(waiting)

                def before(row: dict) -> None:
                    on_step(state["read"] + result["chats"], state["total"], row["next_at"])
                for part, answer in asked(parts(waiting, failed), pool, before):
                    row = part.row
                    if row["chat"] in failed:
                        continue
                    try:
                        found, newest = answer.result()
                        found = extract.without_repeats(found, part.piece, part.folder, newest)
                        saved = journal.save_piece(reading, part.chat, part.reached, part.is_last, found, part.folder)
                        saved["events"] += confirm.confirm(saved["events"], reading, extract.ask_twice, said)
                    except (extract.BadReply, OSError):
                        journal.mark_failed(row["chat"])
                        failed.add(row["chat"])
                        events, failed_in_a_row = [], failed_in_a_row + 1
                        if failed_in_a_row == BAD_REPLIES_ALLOWED:
                            raise Problem("Three conversations in a row could not be read. Try again later.") from None
                        continue
                    events += saved["events"]
                    result["refused"] += saved["refused"]
                    if part.is_last:
                        damaged += part.chat["damaged"]
                        failed_in_a_row = 0
                        result["chats"] += 1
                        result["left"] -= 1
                        on_read(row["next_at"], events)
                        events = []
        except Problem as problem:
            result["problem"] = str(problem)
    skipped = [f"{damaged} damaged lines were skipped." if damaged else "",
               f"{len(failed)} could not be read and are tried again next time." if failed else ""]
    result["problem"] = " ".join(part for part in (result["problem"], *skipped) if part)
    return result
