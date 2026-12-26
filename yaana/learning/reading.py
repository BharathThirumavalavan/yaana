from collections.abc import Callable
from pathlib import Path

from yaana.learning import extract, journal, sources
from yaana.memory import store
from yaana.memory.store import Problem

BAD_REPLIES_ALLOWED = 3


def ignore(*step: object) -> None:
    return


def read_chat(chat: dict, reading: int, before_piece: Callable[[], object]) -> dict:
    folder = chat["folder"] if chat["folder"] and Path(chat["folder"]).is_dir() else None
    found = {"events": [], "refused": 0}
    pieces = list(extract.pieces(chat))
    for number, (piece, reached) in enumerate(pieces, 1):
        before_piece()
        seen = extract.seen_in(piece, folder) if any(message["who"] == "user" for message in piece) else []
        saved = journal.save_piece(reading, chat, reached, number == len(pieces), seen, folder)
        found["events"] += saved["events"]
        found["refused"] += saved["refused"]
    return found


# "on_step" gets how many are read, of how many, and the date it is at. "on_read" gets the date and what happened to the memories.
# Either may raise journal.Paused. "how" says who started it, so that something else than a person can be told apart
def run(how: str, on_step: Callable[[int, int, str | None], object] = ignore, on_read: Callable[[str | None, list[dict]], object] = ignore) -> dict:
    result = {"chats": 0, "refused": 0, "left": 0, "problem": ""}
    failed = damaged = failed_in_a_row = 0
    with store.only_reader():
        try:
            with journal.a_reading(how) as reading:
                rows = journal.look()
                waiting, state = journal.to_read(rows), journal.progress(rows)
                result["left"] = len(waiting)
                for row in waiting:
                    def before_piece(row: dict = row) -> None:
                        on_step(state["read"] + result["chats"], state["total"], row["next_at"])
                    try:
                        chat = sources.load(row["path"], row["turns_read"])
                        damaged += chat["damaged"]
                        found = read_chat(chat, reading, before_piece)
                    except (extract.BadReply, OSError):
                        journal.mark_failed(row["chat"])
                        failed, failed_in_a_row = failed + 1, failed_in_a_row + 1
                        if failed_in_a_row == BAD_REPLIES_ALLOWED:
                            raise Problem("Three conversations in a row could not be read. Try again later.") from None
                        continue
                    failed_in_a_row = 0
                    result["chats"] += 1
                    result["left"] -= 1
                    result["refused"] += found["refused"]
                    on_read(row["next_at"], found["events"])
        except Problem as problem:
            result["problem"] = str(problem)
    skipped = [f"{damaged} damaged lines were skipped." if damaged else "",
               f"{failed} could not be read and are tried again next time." if failed else ""]
    result["problem"] = " ".join(part for part in (result["problem"], *skipped) if part)
    return result
