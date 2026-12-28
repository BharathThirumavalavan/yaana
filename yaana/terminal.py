import os
import shutil
import sys
import textwrap
from collections.abc import Iterator
from datetime import datetime

from yaana.learning import background, journal
from yaana.memory import store

WIDEST = 100
MOST_HISTORY = 40
MENU = (("1", "Read new conversations"), ("2", "See what Yaana knows"), ("3", "See the history"), ("4", "Open the page with the map"),
        ("5", "Turn background reading on or off"))
HAPPENED = {store.FIRST_SEEN: "Noticed", store.BECAME_USED: "Learned", store.DROPPED: "Less sure", store.REPLACED: "Replaced",
            store.MARKED_WRONG: "Marked wrong", store.TAKEN_BACK: "Answer taken back", "answered right": "You confirmed", "answered sometimes": "You said sometimes"}
ENDED = {"done": "read everything", "paused": "paused", "cut off": "was cut off", None: "still going on"}


def is_live() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def styled(text: str, code: str) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if sys.stdout.isatty() and "NO_COLOR" not in os.environ else text


def title(text: str) -> None:
    print(styled(text, "1"))


def say(text: str, indent: str = "", first: str | None = None) -> None:
    width = min(shutil.get_terminal_size().columns - 1, WIDEST)
    print(textwrap.fill(text, width, initial_indent=indent if first is None else first, subsequent_indent=indent, break_on_hyphens=False))


def day_of(moment: str, with_year: bool = False) -> str:
    when = datetime.fromisoformat(moment)
    when = when.astimezone() if when.tzinfo else when
    return f"{when.day} {when:%B}{f' {when.year}' if with_year or when.year != datetime.now().year else ''}"


def count(number: int, one: str) -> str:
    return f"{number} {one}{'' if number == 1 else 's'}"


def ask(question: str, allowed: tuple[str, ...]) -> str:
    while True:
        try:
            given = input(f"{question} ").strip().lower()
        except EOFError:
            return ""
        if not given or given in allowed:
            return given
        print(f"Type {', '.join(allowed[:-1])} or {allowed[-1]}, or press Enter to leave it.")


def said(row: dict) -> str:
    return f'"{row["word"]}" means: {row["text"]}' if row["word"] else row["text"]


def progress_line(state: dict) -> str:
    if not state["total"]:
        return "No Claude Code conversations were found on this computer. Yaana learns from those."
    if not state["up_to"]:
        since = f", from {day_of(state['from'])} on" if state["from"] else ""
        return f"Nothing has been read yet. {count(state['total'], 'conversation')} can be read{since}."
    return f"Read up to {day_of(state['up_to'])}, {state['read']} of {count(state['total'], 'conversation')}."


def show_start() -> None:
    rows = store.memories()
    used, learning = sum(row["used"] for row in rows), sum(is_learning(row) for row in rows)
    title("Yaana")
    say(f"It knows {count(used, 'thing')} about you and your projects, and is still learning {learning}.")
    say(progress_line(journal.progress(journal.look())))
    print(f"Background reading is {'on' if background.is_on() else 'off'}.")


def home() -> int:
    show_start()
    if not is_live():
        return 0
    actions = {"1": read, "2": show_list, "3": show_history, "4": open_page,
               "5": lambda: set_background("off" if background.is_on() else "on")}
    while True:
        print()
        for key, label in MENU:
            print(f"  {key}  {label}")
        given = ask("Choose a number, or press Enter to leave:", tuple(actions))
        if not given:
            return 0
        print()
        try:
            actions[given]()
        except store.Problem as problem:
            print(problem)


def set_background(turn: str | None, is_agreed: bool = False) -> int:
    from yaana import ME
    if turn == "off":
        print("Background reading is off. yaana read still works." if background.turn_off() else "Background reading was not on.")
        return 0
    if turn is None or background.is_on():
        print(f"Background reading is {'on' if background.is_on() else 'off'}. Type yaana background {'off' if background.is_on() else 'on'} to change that.")
        return 0
    say("Whenever a Claude Code session starts, Yaana then reads the conversations it has not read yet, starting now. Their text goes to Claude "
        "through your own Claude Code and uses your Claude allowance. Passwords, keys, pasted text and personal details are taken out first. "
        "This adds one line to Claude Code's settings; yaana background off takes it out again.")
    if not is_agreed and not is_live():
        print("Nothing was changed. Do this in a terminal, or add --yes.")
        return 1
    if not is_agreed and ask("Turn it on? y or n:", ("y", "n")) != "y":
        print("It stays off.")
        return 0
    background.turn_on(ME)
    background.start(ME)
    print("Background reading is on. Type yaana at any time to see how far it is.")
    return 0


def open_page() -> int:
    from yaana.assistant import command_file
    from yaana import ME
    print(command_file.open_in_background(ME))
    return 0


def may_start(is_agreed: bool) -> bool:
    if is_agreed or journal.has_started():
        return True
    state = journal.progress(journal.look())
    if not state["unread"]:
        return True
    since = f", from {day_of(state['from'])} on" if state["from"] else ""
    say(f"This sends the text of {count(state['unread'], 'conversation')}{f"{since}," if since else ""} to Claude, through your own Claude Code, and uses your Claude "
        "allowance. Passwords, keys, pasted text and personal details are taken out first. You can pause with Ctrl+C at any time, and it goes on from there.")
    if not is_live():
        print("Nothing was read. Start the first reading in a terminal, or add --yes.")
        return False
    return ask("Start? y or n:", ("y", "n")) == "y"


class Screen:
    def __init__(self) -> None:
        self.at = ""

    def status(self, text: str) -> None:
        if sys.stdout.isatty():
            print(f"\r\x1b[K{text}", end="", flush=True)

    def on_step(self, done: int, total: int, moment: str | None) -> None:
        self.at = f"{done + 1} of {total}"
        self.status(f"Reading {self.at}{f', from {day_of(moment)}' if moment else ''} ...")

    def on_read(self, moment: str | None, events: list[dict]) -> None:
        self.status("")
        texts = {row["id"]: said(row) for row in store.memories()} if events else {}
        print(f"{styled(day_of(moment) if moment else 'No date', '1')}  {self.at}{'' if events else '  nothing new'}", flush=True)
        for event in without_repeats(events):
            show_event(event["what"], texts[event["memory"]])


# what was noticed and learned at once is only learned
def without_repeats(events: list[dict]) -> Iterator[dict]:
    learned = {event["memory"] for event in events if event["what"] == store.BECAME_USED}
    return (event for event in events if event["what"] != store.FIRST_SEEN or event["memory"] not in learned)


def show_event(what: str, text: str) -> None:
    label = f"  {HAPPENED.get(what, what):<{len('Answer taken back')}}  "
    say(text, " " * len(label), label)


def read(is_agreed: bool = False) -> int:
    if not may_start(is_agreed):
        return 1
    from yaana.learning import reading
    screen = Screen()
    try:
        result = reading.run("terminal", screen.on_step, screen.on_read)
    except KeyboardInterrupt:
        screen.status("")
        print("Paused. Nothing is lost.", progress_line(journal.progress(journal.look())))
        print("Type yaana read to go on from there.")
        return 0
    screen.status("")
    if result["problem"]:
        say(f"Note: {result['problem']}")
    print(progress_line(journal.progress(journal.look())) if result["chats"] or result["left"] else "Every conversation has been read.")
    if is_live():
        ask_questions()
    return 1 if result["problem"] and not result["chats"] else 0


def ask_questions() -> None:
    for question in store.questions():
        rows = question["memories"]
        print()
        if question["word"]:
            print(f'What do you mean by "{question["word"]}"? Enter skips.')
            for number, row in enumerate(rows, 1):
                say(row["text"], "     ", f"  {number}  ")
            print("  n  None of these")
            given = ask("Your answer:", (*(str(number) for number in range(1, len(rows) + 1)), "n"))
            chosen, answer = (rows, "wrong") if given == "n" else ([rows[int(given) - 1]], "right") if given else ([], "")
        else:
            say(f"Is this true? {store.as_line(rows[0])}")
            given = ask("y, n or s for sometimes. Enter skips:", ("y", "n", "s"))
            chosen, answer = (rows, {"y": "right", "n": "wrong", "s": "sometimes"}[given]) if given else ([], "")
        if chosen:
            store.answer([row["id"] for row in chosen], answer)
            print("Saved.")
        else:
            store.skip([row["id"] for row in rows])


def is_learning(row: dict) -> bool:
    return not row["used"] and not row["past"] and row["answer"] != "wrong"


def show_rows(name: str, rows: list[dict]) -> None:
    if not rows:
        return
    print()
    title(name)
    projects = store.project_names()
    for row in rows:
        say(said(row).rstrip(".") + ".", "      ", f"{row['number']:>4}  ")
        limits = [f"{label}: {row[part].rstrip('.')}." for label, part in (("When", "when"), ("Except", "except")) if row[part]]
        sure = {"right": "you confirmed it", "sometimes": "sometimes, you said"}.get(row["answer"], f"{row['confidence']}% sure")
        where = {store.EVERYWHERE: "every project", store.ON_TRIAL: "every project, on trial", store.IN_PROJECT: f"only in {projects.get(row['home'], 'one project')}"}.get(row["scope"])
        say(" ".join([*limits, f"({', '.join(filter(None, [where, sure, count(row['days'], 'day'), count(row['chats'], 'conversation')]))})"]), "      ")


def show_list() -> int:
    rows, projects = store.memories(), store.project_names()
    used = [row for row in rows if row["used"]]
    if not used and not any(map(is_learning, rows)):
        print("Yaana knows nothing yet. Type yaana read to let it learn from your conversations.")
        return 0
    title("In use: your assistant can be told these")
    for kind, name in (("want", "What you ask for"), ("debug", "How you find faults"), ("view", "How you like to see things"), ("understanding", "How to explain things to you")):
        show_rows(name, [row for row in used if row["kind"] == kind])
    show_rows("Your words", [row for row in used if row["kind"] == "word"])
    for key, name in projects.items():
        show_rows(f"Project {name}", [row for row in used if row["project"] == key])
    show_rows("Still learning: not used yet", [row for row in rows if is_learning(row)])
    print("\nWrong? Type yaana wrong and the number. yaana undo takes that back.")
    return 0


def mark_wrong(number: int) -> int:
    row = next((row for row in store.memories() if row["number"] == number), None)
    if not row:
        print(f"There is no number {number}. Type yaana list to see the numbers.")
        return 1
    if row["answer"] == "wrong":
        print(f"Number {number} was already marked wrong.")
        return 0
    store.answer([row["id"]], "wrong")
    say(f"Removed: {said(row)}")
    print("Yaana will not use it or learn it again. yaana undo takes this back.")
    return 0


def undo() -> int:
    row = store.undo_wrong()
    say(f"Back again: {row['text']}" if row else "Nothing is marked wrong, so there is nothing to take back.")
    return 0


def show_history(is_whole: bool = False) -> int:
    events, readings = journal.history()
    entries = [(event["at"], "event", event) for event in without_repeats_by_moment(events)] + [(row["started"], "reading", row) for row in readings]
    entries.sort(key=lambda entry: entry[0])
    if not entries:
        print("Nothing has happened yet. Type yaana read to start.")
        return 0
    shown = entries if is_whole else entries[-MOST_HISTORY:]
    if len(shown) < len(entries):
        print(f"The newest {len(shown)} of {len(entries)}. yaana history --all shows the rest.")
    last_day = ""
    for moment, kind, row in shown:
        if day_of(moment, True) != last_day:
            last_day = day_of(moment, True)
            print()
            title(last_day)
        if kind == "event":
            show_event(row["what"], said(row))
        else:
            until = f", up to {day_of(row['to_date'])}" if row["to_date"] else ""
            say(f"Reading from the {row['how']}: {count(row['chats'], 'conversation')}{until}. It {ENDED.get(row['why_ended'], f'stopped. {row['why_ended']}')}.", "    ", "  ")
    return 0


def without_repeats_by_moment(events: list[dict]) -> list[dict]:
    learned = {(event["memory"], event["reading"]) for event in events if event["what"] == store.BECAME_USED and event["reading"]}
    return [event for event in events if event["what"] != store.FIRST_SEEN or (event["memory"], event["reading"]) not in learned]
