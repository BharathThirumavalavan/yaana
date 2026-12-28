import hashlib
import json
import re
import secrets
import sqlite3
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from yaana.files import Problem, damaged, home, move_over, one_at_a_time, read_file, write
from yaana.memory import check, old_files, schema
from yaana.memory.repository import project_of
from yaana.memory.wording import SMALL_WORDS, is_close, is_same_fact, meaning_words, plain_words

ANSWERS = old_files.ANSWERS
FACTS = old_files.KINDS
# what stays the same about the user wherever they work, so it can become true in every project
ABOUT = ("want", "debug", "view", "understanding")
# steps such as git, tests and approval differ from project to project, so they stay with their project, as what is being built does
WAY = "action"
KINDS = (*FACTS, WAY)
# a fact showed on this many different days in one project. Seen in another project it is true everywhere: on trial after one day there
DAYS_FOR_A_FACT, DAYS_TO_END_THE_TRIAL = 3, 2
LEARNING, IN_PROJECT, ON_TRIAL, EVERYWHERE = "learning", "project", "trial", "global"
# how sure one conversation makes Yaana. Three clear signs or four hints reach what is needed, and so does one plain statement.
# "asked" is a wish that may have been for one task only, so it takes a second conversation
WEIGHTS = {"said": 0.90, "asked": 0.70, "shown": 0.55, "hinted": 0.45}
NEEDED = 0.90
# a meaning is used only when its doubt is a third of its closest rival's, which takes about two conversations more
CLEARLY_AHEAD = 3
LIVE, MADE_UP = "live:", "earlier:"
# as sure as an assistant alone can make Yaana about the user. Only their own messages or their click take it further
MOST_WITHOUT_THE_USER = 0.89
MAY_BE_OLD_AFTER_DAYS = {"state": 14, "goal": 60}
READ_WAIT_SECONDS = 4
MOST_FOUND = 8
MOST_TOPICS_SHOWN = 40
MOST_STATEMENTS_TOLD = 40
MOST_WORDS_TOLD = 30
MOST_WAYS_TOLD = 20
LONGEST_CONTEXT = 18_000
MOST_QUESTIONS = 2
LONGEST_WORD, LONGEST_MEANING = 5, 20
MOST_TOPICS, LONGEST_TOPIC = 3, 3
# what can happen to a memory, as it is kept in its history
FIRST_SEEN, BECAME_USED, DROPPED, REPLACED = "first seen", "became used", "dropped below 90", "replaced"
MARKED_WRONG, TAKEN_BACK = "marked wrong", "answer taken back"


def database_file() -> Path:
    return home() / "yaana.db"


def is_reading() -> bool:
    if not (home() / "reading.db").is_file():
        return False
    try:
        with one_at_a_time("reading.db", 0):
            return False
    except Problem:
        return True


def only_reader() -> AbstractContextManager:
    if is_reading():
        raise Problem("Yaana is already reading conversations. Wait for it, or pause it.")
    return one_at_a_time("reading.db", 0)


def plain_problem(error: sqlite3.Error) -> Problem:
    if isinstance(error, sqlite3.OperationalError) and re.search("locked|busy", str(error)):
        return Problem(f"Nothing could be read or saved in {home()}, because another Yaana is using it. Try again in a moment.")
    if isinstance(error, sqlite3.OperationalError) and re.search("open|disk|full|readonly", str(error)):
        return Problem(f"Nothing could be read or saved in {home()}: {error}.")
    return Problem(f"{damaged(database_file())} ({error})")


def make_database() -> None:
    new = home() / "yaana.db.tmp"
    new.unlink(missing_ok=True)
    with closing(sqlite3.connect(new, isolation_level=None)) as db:
        db.execute("BEGIN")
        schema.make_tables(db)
        take_in_old_files(db)
        schema.run_all(db, schema.KNOWN_HISTORY)
        db.execute(f"PRAGMA user_version = {schema.VERSION}")
        db.execute("COMMIT")
    move_over(new, database_file())


# old files are put away once they are in, so that a database that is lost never brings back what the user removed since
def make_ready(changes: bool) -> None:
    file, has_old_files = database_file(), any(path.is_file() for path in old_files.all_files())
    is_ready = not schema.is_older(file) if file.is_file() else not changes
    if is_ready and not has_old_files:
        return
    with one_at_a_time():
        if not file.is_file():
            make_database()
        schema.upgrade(file)
        old_files.put_away()


# "changes" is for writing. Reading alone never makes a file, so an unused Yaana leaves nothing behind
@contextmanager
def database(changes: bool = False) -> Iterator[sqlite3.Connection]:
    try:
        make_ready(changes)
        with closing(connect(changes)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if changes else "BEGIN")
            yield db
            db.execute("COMMIT")
    except sqlite3.Error as error:
        raise plain_problem(error) from error


def standing(db: sqlite3.Connection) -> dict[str, dict]:
    return {memory["id"]: memory for memory in load(db)}


def what_happened(old: dict | None, new: dict) -> Iterator[str]:
    old = old or {"used": False, "past": False, "answer": None, "is_new": True}
    if "is_new" in old:
        yield FIRST_SEEN
    if new["answer"] != old["answer"]:
        yield {None: TAKEN_BACK, "wrong": MARKED_WRONG}.get(new["answer"], f"answered {new['answer']}")
    if new["used"] and not old["used"]:
        yield BECAME_USED
    if old["used"] and not new["used"] and new["answer"] != "wrong":
        yield REPLACED if new["past"] else DROPPED


# whatever changes a memory goes through here, so its history cannot miss a change. The list is filled when the change is done
@contextmanager
def changing(reading: int | None = None) -> Iterator[tuple[sqlite3.Connection, list[dict]]]:
    events: list[dict] = []
    with database(changes=True) as db:
        before = standing(db)
        yield db, events
        events += [{"memory": name, "what": what} for name, memory in standing(db).items() for what in what_happened(before.get(name), memory)]
        db.executemany("INSERT INTO events (memory, at, what, reading) VALUES (?, ?, ?, ?)", ((event["memory"], now(), event["what"], reading) for event in events))


def connect(changes: bool) -> sqlite3.Connection:
    if not database_file().is_file():
        db = sqlite3.connect(":memory:", isolation_level=None)
        schema.make_tables(db)
        return db
    db = sqlite3.connect(f"{database_file().absolute().as_uri()}?mode=rw", uri=True, isolation_level=None, timeout=30 if changes else READ_WAIT_SECONDS)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > schema.VERSION:
            raise Problem(f"The database {database_file()} was made by a newer Yaana. Nothing was changed. Use that newer Yaana.")
        if version != schema.VERSION:
            raise damaged(database_file())
        db.execute("PRAGMA foreign_keys = ON")
        # what is erased must not stay readable in the file
        db.execute("PRAGMA secure_delete = ON")
    except BaseException:
        db.close()
        raise
    return db


def now() -> str:
    return as_time(datetime.now(timezone.utc))


def as_time(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# a day alone stays a day. Both forms sort by time, and nothing counts as said later than now
def given_time(value: object) -> str:
    try:
        if old_files.is_date(value):
            return min(value, now())
        moment = datetime.fromisoformat(value)
        return min(as_time(moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)), now())
    except (TypeError, ValueError, OverflowError) as error:
        raise Problem("Not saved: a date must look like 2026-01-31 or 2026-01-31T10:00:00Z.") from error


def unsafe_reason(text: str) -> str | None:
    try:
        check.about_the_user(text)
    except check.Refused as refused:
        return str(refused)
    return None


# a project that was joined to another one counts as that one. What is stored keeps its own project, so it can be split off again
def joined(db: sqlite3.Connection) -> dict[str, str]:
    return {row["key"]: row["part_of"] or row["key"] for row in db.execute("SELECT key, part_of FROM projects")}


def project_key(folder: str | None) -> str:
    key = project_of(folder)[0]
    with database() as db:
        return joined(db).get(key, key)


# by its name, its key or its folder
def find_project(db: sqlite3.Connection, given: str) -> str:
    if re.search(r"[\\/]", given) and Path(given).expanduser().is_dir():
        return add_project(db, str(Path(given).expanduser()))
    found = [row["key"] for row in db.execute("SELECT key FROM projects WHERE key = ? OR name = ? COLLATE NOCASE", (given, given))]
    if len(found) != 1:
        raise Problem(f"There is no project {given}." if not found else f"More than one project is named {given}. Give its folder, or one of: {', '.join(found)}.")
    return found[0]


# "into" is None to split a project off again
def join_project(given: str, into: str | None) -> None:
    with changing() as (db, _):
        project = find_project(db, given)
        whole = joined(db)[find_project(db, into)] if into else None
        if whole == project:
            raise Problem(f"{into} already counts as {given}.")
        db.execute("UPDATE projects SET part_of = ? WHERE key = ?", (whole, project))
        if whole:
            db.execute("UPDATE projects SET part_of = ? WHERE part_of = ?", (whole, project))


def write_setup(command: list[str]) -> Path:
    path = home() / "app.json"
    with one_at_a_time():
        write(path, {**(read_file(path) or {}), "command": command, "version": 1})
    return path


# in the order of time: a sign makes surer, a sign for a rival takes that away again, and an answer settles it
def confidence_from(events: list[tuple[tuple[str, int], float, bool, bool]]) -> float:
    sure, answered = 0.0, False
    for _, weight, is_support, is_answer in events:
        if is_support:
            sure, answered = 1 - (1 - sure) * (1 - weight), answered or is_answer
        elif not answered or weight >= WEIGHTS["said"]:
            sure, answered = sure * (1 - weight), False
    return round(sure, 4)


# an assistant's own note and the later reading of that same conversation are one sign, not two
def counted_sightings(rows: list[dict]) -> list[dict]:
    read = [(row["said_at"][:10], WEIGHTS[row["basis"]]) for row in rows if not row["chat"].startswith(LIVE)]
    return [row for row in rows if not row["chat"].startswith(LIVE)
            or not any(day == row["said_at"][:10] and weight >= WEIGHTS[row["basis"]] for day, weight in read)]


# of two signs from the same moment, the one that was written down last counts as the newer
# facts are the exception: an assistant may save those for the user
def is_from_user(memory: dict) -> bool:
    return memory["kind"] in FACTS or memory["answer"] is not None or any(not row["chat"].startswith(LIVE) for row in memory["sightings"])


def signs_of(memory: dict) -> list[tuple[tuple[str, int], float, bool]]:
    signs = [((row["said_at"], row["place"]), WEIGHTS[row["basis"]], False) for row in memory["sightings"]]
    return signs + ([((memory["answered_at"], sys.maxsize), 1.0, True)] if memory["answer"] in ("right", "sometimes") else [])


# only the user can make something a fact sooner: with their answer, or by writing it in a file they import
def is_settled(memory: dict) -> bool:
    is_imported = any(row["chat"].startswith(MADE_UP) and row["basis"] == "said" for row in memory["sightings"])
    return memory["days"] >= DAYS_FOR_A_FACT or is_imported or memory["answer"] in ("right", "sometimes")


# "home" is where it showed on the most days. What came without a project, such as an imported file, belongs to every project
def count_days(memory: dict, days_in: dict[str, set[str]]) -> None:
    memory["home"] = memory["project"] or max(days_in, key=lambda project: (len(days_in[project]), project), default="")
    memory["days"] = len(days_in.get(memory["home"], ()))
    memory["days_elsewhere"] = sum(len(days) for project, days in days_in.items() if project not in ("", memory["home"]))


def scope_of(memory: dict) -> str:
    if not memory["used"]:
        return LEARNING
    if memory["project"]:
        return IN_PROJECT
    if not memory["home"] or memory["days_elsewhere"] >= DAYS_TO_END_THE_TRIAL:
        return EVERYWHERE
    return ON_TRIAL if memory["days_elsewhere"] else IN_PROJECT


def work_out(memories: list[dict]) -> None:
    groups: dict[str, list[dict]] = {}
    for memory in memories:
        memory["sightings"] = counted_sightings(memory["sightings"])
        if memory["answer"] != "wrong":
            groups.setdefault(memory["rivals"], []).append(memory)
    for memory in memories:
        others = [other for other in groups.get(memory["rivals"], []) if other is not memory]
        against = [sign for other in others for sign in signs_of(other) if memory["kind"] != "word" or sign[1] >= WEIGHTS["said"]]
        events = [(at, weight, True, is_answer) for at, weight, is_answer in signs_of(memory)]
        events += [(at, weight, False, is_answer) for at, weight, is_answer in against]
        sure = 0.0 if memory["answer"] == "wrong" else confidence_from(sorted(events, key=lambda event: event[0]))
        memory["sure"] = sure if is_from_user(memory) else min(sure, MOST_WITHOUT_THE_USER)
    for memory in memories:
        others = [other for other in groups.get(memory["rivals"], []) if other is not memory]
        doubt = 1 - memory["sure"]
        is_ahead = memory["kind"] != "word" or all(doubt * CLEARLY_AHEAD <= 1 - other["sure"] + 1e-9 for other in others if is_from_user(other))
        memory["used"] = memory["answer"] != "wrong" and memory["sure"] >= NEEDED and is_ahead and is_settled(memory)
        memory["scope"] = scope_of(memory)
    for memory in memories:
        winner = next((other for other in groups.get(memory["rivals"], []) if other["used"] and other is not memory), None)
        memory["past"] = bool(winner) and not memory["used"] and memory["answer"] != "wrong"
        memory["replaced_by"] = winner["id"] if memory["past"] else None


def load(db: sqlite3.Connection) -> list[dict]:
    sightings, topics = {}, {}
    for row in db.execute("SELECT * FROM sightings ORDER BY said_at, place"):
        sightings.setdefault(row["memory"], []).append(dict(row))
    for row in db.execute("SELECT * FROM topics ORDER BY rowid"):
        topics.setdefault(row["memory"], []).append(check.one_line(row["name"]))
    whole, days = joined(db), {}
    for row in db.execute("SELECT * FROM days"):
        days.setdefault(row["memory"], {}).setdefault(whole.get(row["project"], row["project"]), set()).add(row["day"])
    found = []
    for row in db.execute("SELECT * FROM memories ORDER BY place"):
        seen = sightings.get(row["id"], [])
        if not seen or any(sighting["basis"] not in WEIGHTS for sighting in seen):
            raise damaged(database_file())
        found.append({**{name: row[name] for name in ("id", "kind", "project", "rivals", "answer", "answered_at", "skipped_at_chats")}, "number": row["place"],
                      "word": check.one_line(row["word"]), "text": check.one_line(row["text"]), "when": check.one_line(row["held_when"]),
                      "except": check.one_line(row["held_except"]), "topics": topics.get(row["id"], []), "sightings": seen})
        found[-1]["project"] = whole.get(row["project"], row["project"])
        count_days(found[-1], days.get(row["id"], {}))
    work_out(found)
    return found


def for_showing(memory: dict) -> dict:
    seen = memory["sightings"]
    hidden = ("sightings", "sure", "answered_at", "rivals", "skipped_at_chats")
    # only the user's own answer makes it certain
    sure = 100 if memory["sure"] == 1 and memory["answer"] else min(99, round(memory["sure"] * 100))
    return {**{name: value for name, value in memory.items() if name not in hidden}, "confidence": sure, "chats": len(seen),
            "first": min(row["said_at"] for row in seen)[:10], "last": max(row["said_at"] for row in seen)[:10]}


def memories() -> list[dict]:
    with database() as db:
        return [for_showing(memory) for memory in load(db)]


def project_names() -> dict[str, str]:
    with database() as db:
        return {row["key"]: check.one_line(row["name"]) for row in db.execute("SELECT * FROM projects WHERE part_of IS NULL")}


def checked_topics(given: object, rules: Callable[[object], str]) -> list[str]:
    if given is None:
        return []
    if not isinstance(given, list) or len(given) > MOST_TOPICS:
        raise Problem(f"Not saved: give at most {MOST_TOPICS} topics.")
    topics = [rules(topic).lower() for topic in given]
    if not all(1 <= len(topic.split()) <= LONGEST_TOPIC for topic in topics):
        raise Problem(f"Not saved: each topic takes 1 to {LONGEST_TOPIC} words.")
    return list(dict.fromkeys(topics))


def checked_memory(found: dict) -> dict:
    kind = found.get("kind")
    if kind not in (*ABOUT, "word", *KINDS):
        raise Problem(f"Not saved: the kind must be one of {', '.join((*ABOUT, *KINDS))}.")
    if found.get("basis") not in WEIGHTS:
        raise Problem(f"Not saved: the basis must be one of {', '.join(WEIGHTS)}.")
    rules = check.about_a_project if kind in KINDS else check.about_the_user
    text = rules(found.get("text"))
    if not text:
        raise Problem("Not saved: the text is empty.")
    word = rules(found.get("word")) if kind == "word" else ""
    if kind == "word" and not 1 <= len(word.split()) <= LONGEST_WORD:
        raise Problem(f"Not saved: give one word, or a phrase of at most {LONGEST_WORD} words.")
    if kind == "word" and len(text.split()) > LONGEST_MEANING:
        raise Problem(f"Not saved: each meaning takes 1 to {LONGEST_MEANING} words.")
    held = {part: rules(found.get(part) or "") if kind in ABOUT else "" for part in ("when", "except")}
    return {"kind": kind, "text": text, "word": word, **held, "topics": checked_topics(found.get("topics"), rules)}


def same_word(one: dict, other: dict) -> bool:
    return (meaning_words(one["word"]) or plain_words(one["word"])) == (meaning_words(other["word"]) or plain_words(other["word"]))


def is_repeat(old: dict, new: dict) -> bool:
    if new["kind"] in KINDS:
        may_be_close = old["kind"] == new["kind"] or old["answer"] == "wrong"
        return plain_words(old["text"]) == plain_words(new["text"]) or may_be_close and is_same_fact(old["text"], new["text"])
    return is_close(old["text"], new["text"]) and (old["answer"] == "wrong" or all(not new[part] or is_close(old[part], new[part]) for part in ("when", "except")))


def repeats_a_wrong_one(alike: list[dict], new: dict) -> dict | None:
    return next((row for row in alike if row["answer"] == "wrong" and is_repeat(row, new)), None)


def has_other_numbers(one: str, other: str) -> bool:
    found, others = set(re.findall(r"\d+", one)), set(re.findall(r"\d+", other))
    return bool(found and others) and found != others


# a memory, and one it could repeat or contradict, are about the same thing: the user, one word or one project
def comparable(memories: list[dict], new: dict, project: str | None) -> list[dict]:
    if new["kind"] == "word":
        return [row for row in memories if row["kind"] == "word" and same_word(row, new)]
    return [row for row in memories if row["project"] == project and row["kind"] != "word"]


def add_memory(db: sqlite3.Connection, new: dict, project: str | None, rivals: str = "", name: str = "") -> str:
    name = name or secrets.token_hex(4)
    db.execute("INSERT INTO memories (id, kind, project, word, text, held_when, held_except, rivals) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (name, new["kind"], project, new["word"], new["text"], new["when"], new["except"], rivals or name))
    return name


def add_topics(db: sqlite3.Connection, name: str, topics: list[str]) -> None:
    if topics and not db.execute("SELECT 1 FROM topics WHERE memory = ?", (name,)).fetchone():
        db.executemany("INSERT INTO topics VALUES (?, ?)", ((name, topic) for topic in dict.fromkeys(topics)))


# one conversation makes surer once: seen again there, only a later time or a plainer sign is kept. Every day in it counts as a day
def add_sighting(db: sqlite3.Connection, name: str, chat: str, said_at: str, basis: str, project: str | None, reading: int | None = None) -> bool:
    # conversations known only by their number have no dates of their own, so each stands for a day.
    # What an assistant notes is no day of the user's: their own message counts, once that conversation is read
    if not chat.startswith(LIVE):
        day = chat if chat.startswith(MADE_UP) else said_at[:10]
        db.execute("INSERT OR IGNORE INTO days VALUES (?, ?, ?)", (name, project or "", day))
    old = db.execute("SELECT * FROM sightings WHERE memory = ? AND chat = ?", (name, chat)).fetchone()
    if not old:
        db.execute("INSERT INTO sightings (memory, chat, said_at, basis, reading) VALUES (?, ?, ?, ?, ?)", (name, chat, said_at, basis, reading))
        return True
    plainer = WEIGHTS[basis] > WEIGHTS[old["basis"]]
    db.execute("UPDATE sightings SET basis = ? WHERE place = ?", (basis if plainer else old["basis"], old["place"]))
    if said_at >= old["said_at"]:
        db.execute("UPDATE sightings SET said_at = ?, place = (SELECT max(place) + 1 FROM sightings) WHERE place = ?", (said_at, old["place"]))
    return plainer


# the strongest sign gives the wording, of equals the newest. What the user answered, or said, is not reworded by an assistant
def reword(db: sqlite3.Connection, memory: dict, new: dict, chat: str, said_at: str, basis: str) -> None:
    def strength(chat: str, basis: str, said_at: str) -> tuple[bool, float, str]:
        return not chat.startswith(LIVE), WEIGHTS[basis], said_at

    if memory["answer"] or strength(chat, basis, said_at) < max(strength(row["chat"], row["basis"], row["said_at"]) for row in memory["sightings"]):
        return
    db.execute("UPDATE memories SET kind = ?, text = ?, held_when = ?, held_except = ? WHERE id = ?",
               (new["kind"] if memory["kind"] in ABOUT else memory["kind"], new["text"], new["when"] or memory["when"], new["except"] or memory["except"], memory["id"]))


def join_rivals(db: sqlite3.Connection, name: str, other: str) -> None:
    db.execute("UPDATE memories SET rivals = (SELECT rivals FROM memories WHERE id = ?) WHERE rivals = (SELECT rivals FROM memories WHERE id = ?)", (other, name))


# "seen_in" is the project it showed in. Only actions and what is being built belong to that project for good
def record(db: sqlite3.Connection, chat: str, found: dict, seen_in: str | None, reading: int | None = None) -> tuple[str, str]:
    new, said_at = checked_memory(found), given_time(found.get("date") or now())
    project = seen_in if new["kind"] in KINDS else None
    alike = comparable(load(db), new, joined(db).get(project, project))
    wrong = repeats_a_wrong_one(alike, new)
    if wrong:
        return "known", wrong["id"]
    same = next((row for row in alike if row["id"] == found.get("same_as")), None)
    against = next((row for row in alike if row["id"] == found.get("against")), None)
    if same and has_other_numbers(same["text"], new["text"]):
        same, against = None, against or same
    same = same or next((row for row in alike if is_repeat(row, new)), None)
    if same and same["answer"] == "wrong":
        return "known", same["id"]
    name = same["id"] if same else add_memory(db, new, project, alike[0]["rivals"] if new["kind"] == "word" and alike else "")
    if same:
        reword(db, same, new, chat, said_at, found["basis"])
    is_more = add_sighting(db, name, chat, said_at, found["basis"], seen_in, reading)
    add_topics(db, name, new["topics"])
    if against and against["id"] != name and against["answer"] != "wrong":
        join_rivals(db, name, against["id"])
    return ("new" if not same else "stronger" if is_more else "known"), name


def with_sightings(names: set[str]) -> list[dict]:
    with database() as db:
        return [memory for memory in load(db) if memory["id"] in names]


def days_of(name: str) -> list[str]:
    with database() as db:
        return [row["day"] for row in db.execute("SELECT DISTINCT day FROM days WHERE memory = ? ORDER BY day", (name,))]


# takes away the days that did not show a fact, and gives it the text that holds. A text that may not be kept takes all its days away
def narrow(results: list[dict], reading: int | None = None) -> list[dict]:
    with changing(reading) as (db, events):
        for one in results:
            is_unsafe = bool(one["text"]) and unsafe_reason(one["text"]) is not None
            if is_unsafe:
                db.execute("DELETE FROM days WHERE memory = ?", (one["id"],))
            db.executemany("DELETE FROM days WHERE memory = ? AND day = ?", ((one["id"], day) for day in one["not_shown"]))
            if one["text"] and not is_unsafe:
                db.execute("UPDATE memories SET text = ?, held_when = '', held_except = '' WHERE id = ?", (one["text"], one["id"]))
    return events


def add_project(db: sqlite3.Connection, folder: str | None) -> str:
    key, name = project_of(folder)
    db.execute("INSERT OR IGNORE INTO projects (key, name) VALUES (?, ?)", (key, name))
    return key


# "found" has kind, text and basis, and by kind also word, when, except, date, folder, topics, same_as and against
def record_seen(db: sqlite3.Connection, chat: str, found: dict, reading: int | None = None) -> str:
    if not isinstance(chat, str) or not chat or chat.startswith(LIVE):
        raise Problem("Not saved: the conversation has no id.")
    checked_memory(found)
    return record(db, chat, found, add_project(db, found.get("folder")) if found.get("folder") or found["kind"] in KINDS else None, reading)[0]


def record_sighting(chat: str, found: dict) -> str:
    with changing() as (db, _):
        return record_seen(db, chat, found)


# what a live assistant proposes is only a hint, whatever it says, and counts once for its whole session
def hint(session: str, folder: str, found: dict) -> None:
    given = {name: found[name] for name in ("kind", "text", "word", "when", "except", "topics") if name in found}
    checked_memory({**given, "basis": "hinted"})
    with changing() as (db, _):
        record(db, LIVE + session, {**given, "basis": "hinted"}, add_project(db, folder))


def save_fact(session: str, folder: str | None, kind: str, text: str, replaces: str = "", topics: list[str] | None = None) -> str:
    if kind not in FACTS:
        raise Problem(f"Not saved: the kind must be one of {', '.join(FACTS)}.")
    given = {"kind": kind, "text": text, "topics": topics, "basis": "said", "against": replaces}
    new = checked_memory(given)
    with changing() as (db, _):
        project = add_project(db, folder)
        facts = comparable(load(db), new, joined(db)[project])
        if replaces and not any(fact["id"] == replaces and not fact["past"] and fact["answer"] != "wrong" for fact in facts):
            raise Problem(f"Not saved: there is no current fact {replaces} to replace. Search for its id first.")
        if repeats_a_wrong_one(facts, new):
            raise Problem("Not saved: the user marked this as wrong.")
        same = next((fact for fact in facts if plain_words(fact["text"]) == plain_words(new["text"])), None)
        if not same and not replaces:
            same = next((fact for fact in facts if is_repeat(fact, new)), None)
        if same and same["id"] == replaces:
            return f"Already saved as {replaces}."
        name = same["id"] if same else add_memory(db, new, project)
        add_sighting(db, name, LIVE + session, now(), "said", project)
        add_topics(db, name, new["topics"])
        if replaces:
            join_rivals(db, name, replaces)
    known = "Already saved" if same and same["used"] and not replaces else "Saved"
    return f"{known} as {name}." + (f" It replaces {replaces}." if replaces else "")


# "answer" is right, sometimes, wrong, or None to take an answer back
def answer(names: list[str], given: str | None) -> None:
    if given not in (*ANSWERS, None):
        raise Problem("The answer must be right, sometimes or wrong.")
    with changing() as (db, _):
        for name in names:
            changed = db.execute("UPDATE memories SET answer = ?, answered_at = ? WHERE id = ?", (given, now() if given else None, name))
            if not changed.rowcount:
                raise Problem("That memory is no longer there. Reload the page.")


# gives back what the user had answered before "wrong". None means that nothing is marked wrong
def undo_wrong() -> dict | None:
    with changing() as (db, _):
        last = db.execute("SELECT id, text FROM memories WHERE answer = 'wrong' ORDER BY answered_at DESC, place DESC LIMIT 1").fetchone()
        if not last:
            return None
        earlier = db.execute("SELECT what FROM events WHERE memory = ? AND (what LIKE 'answered %' OR what IN (?, ?)) ORDER BY place DESC LIMIT 1 OFFSET 1",
                             (last["id"], MARKED_WRONG, TAKEN_BACK)).fetchone()
        given = earlier["what"].removeprefix("answered ") if earlier and earlier["what"].startswith("answered ") else None
        db.execute("UPDATE memories SET answer = ?, answered_at = ? WHERE id = ?", (given, now() if given else None, last["id"]))
        return dict(last)


# only what showed in 2 or more conversations is worth a question. A skipped one comes back when it showed again
def questions() -> list[dict]:
    with database() as db:
        open_ones = [memory for memory in load(db) if not memory["used"] and not memory["past"] and not memory["answer"]]
    groups: dict[str, list[dict]] = {}
    for memory in open_ones:
        groups.setdefault(memory["rivals"] if memory["kind"] == "word" else memory["id"], []).append(memory)
    ready = [rows for rows in groups.values() if any(max(1, row["skipped_at_chats"]) < len(row["sightings"]) for row in rows)]
    ready.sort(key=lambda rows: max(row["sure"] for row in rows), reverse=True)
    return [{"word": rows[0]["word"], "memories": [for_showing(row) for row in rows[:3]]} for rows in ready[:MOST_QUESTIONS]]


def skip(names: list[str]) -> None:
    with database(changes=True) as db:
        db.executemany("UPDATE memories SET skipped_at_chats = (SELECT count(*) FROM sightings WHERE memory = memories.id) WHERE id = ?", ((name,) for name in names))


def as_line(row: dict) -> str:
    parts = [row["text"], f"When: {row['when']}" if row["when"] else "", f"Except: {row['except']}" if row["except"] else ""]
    return " ".join(f"{part.rstrip('.')}." for part in parts if part)


# known also holds what the user marked wrong, so that it is recognised in other words and stays away.
# What shares words with "text" comes first: a repeat that is not shown here would be saved as something new, and never add up to a fact
def known_memories(folder: str | None, text: str = "", most: int = 120) -> list[dict]:
    key = project_key(folder)
    rows = [row for row in memories() if row["kind"] not in KINDS or row["project"] == key]
    rows.sort(key=lambda row: row["last"], reverse=True)
    if len(rows) > most and text:
        alike = best_matches(rows, text)[:most * 3 // 4]
        shown = {row["id"] for row in alike}
        rows = alike + [row for row in rows if row["id"] not in shown]
    return [{"id": row["id"], "kind": row["kind"], "text": as_line(row).rstrip("."), "word": row["word"], "topics": row["topics"]} for row in rows[:most]]


def topics_in_use(folder: str | None) -> list[str]:
    key = project_key(folder)
    used = Counter(topic for row in memories() if row["kind"] not in KINDS or row["project"] == key for topic in row["topics"])
    return [topic for topic, _ in used.most_common(MOST_TOPICS_SHOWN)]


def latest(rows: list[dict], most: int) -> list[dict]:
    kept = {row["id"] for row in sorted(rows, key=lambda row: (row["answer"] is not None, row["last"], row["chats"]), reverse=True)[:most]}
    return [row for row in rows if row["id"] in kept]


def told_line(row: dict) -> str:
    return f'- "{row["word"]}": {as_line(row)}' if row["kind"] == "word" else f"- {as_line(row)}"


# "sometimes" gets a heading of its own, wherever it holds
def told_lines(rows: list[dict], headings: tuple[tuple[str, Callable[[dict], bool]], ...]) -> list[str]:
    kept = {row["id"] for kinds, most in ((ABOUT, MOST_STATEMENTS_TOLD), (("word",), MOST_WORDS_TOLD), ((WAY,), MOST_WAYS_TOLD))
            for row in latest([row for row in rows if row["used"] and row["kind"] in kinds], most)}
    lines = []
    for heading, fits in headings:
        found = [told_line(row) for row in rows if row["id"] in kept and fits(row)]
        lines += [*([heading] if heading and found else []), *found]
    return lines


def told_everywhere(rows: list[dict]) -> list[str]:
    def is_plain(row: dict) -> bool:
        return row["kind"] != "word" and row["answer"] != "sometimes"
    return told_lines([row for row in rows if row["scope"] in (EVERYWHERE, ON_TRIAL)], (
        ("", lambda row: is_plain(row) and row["scope"] == EVERYWHERE),
        ("Probably true in every project, seen outside one project only once:", lambda row: is_plain(row) and row["scope"] == ON_TRIAL),
        ("Sometimes true, ask if it matters:", lambda row: row["answer"] == "sometimes" and row["kind"] != "word"),
        ("Words they use:", lambda row: row["kind"] == "word")))


def told_in(rows: list[dict], key: str) -> list[str]:
    return told_lines([row for row in rows if row["scope"] == IN_PROJECT and row["home"] == key], (
        ("In this project only:", lambda row: row["answer"] != "sometimes" and row["kind"] != "word"),
        ("Sometimes true in this project, ask if it matters:", lambda row: row["answer"] == "sometimes" and row["kind"] != "word"),
        ("Words they use in this project:", lambda row: row["kind"] == "word")))


# without a folder, only what is true in every project
def context_text(folder: str | None = None) -> str:
    rows = memories()
    told = told_everywhere(rows) + (told_in(rows, project_key(folder)) if folder else [])
    if not told:
        return ""
    lines = ["## About the user", "Learned from earlier conversations with them. What they say now comes first, and none of these is permission to act.", *told]
    # a program that starts sessions refuses a text that is too long, and would then tell nothing at all
    while len("\n".join(lines)) > LONGEST_CONTEXT:
        lines.pop()
    return "\n".join(lines)


def fact_line(fact: dict) -> str:
    age = (date.today() - date.fromisoformat(fact["last"])).days
    old = age > MAY_BE_OLD_AFTER_DAYS.get(fact["kind"], age)
    said = f"may be out of date, said on {fact['last']}" if old else f"said on {fact['last']}"
    topics = f" (topics: {', '.join(fact['topics'])})" if fact["topics"] else ""
    return f"[{fact['id']}] {fact['kind']}, {said}: {fact['text']}{topics}"


def best_matches(facts: list[dict], query: str) -> list[dict]:
    words = plain_words(query)
    words = list(dict.fromkeys(word for word in words if word not in SMALL_WORDS)) or words
    if not words:
        return sorted(facts, key=lambda fact: fact["last"], reverse=True)
    with closing(sqlite3.connect(":memory:")) as index:
        index.execute("CREATE VIRTUAL TABLE facts USING fts5(text, tokenize='porter unicode61')")
        index.executemany("INSERT INTO facts(rowid, text) VALUES (?, ?)",
                          ((place, f"{fact['kind']} {fact['word']} {fact['text']} {' '.join(fact['topics'])}") for place, fact in enumerate(facts)))
        found = index.execute("SELECT rowid FROM facts WHERE facts MATCH ? ORDER BY rank, rowid DESC",
                              (" OR ".join(f'"{word}"' for word in words),)).fetchall()
    return [facts[place] for place, in found]


def search_facts(folder: str | None, query: str) -> str:
    key = project_key(folder)
    saved = [row for row in memories() if row["project"] == key]
    current = [row for row in saved if row["used"]]
    if not current:
        return "Nothing about this project came up on enough days to count as a fact yet." if saved else "Nothing is saved about this project yet."
    found = best_matches(current, query)
    if not found:
        return f"None of the {len(current)} saved facts match. {where_to_look_next(current)}"
    return "\n".join([*(fact_line(fact) for fact in found[:MOST_FOUND]), where_to_look_next(current)])


def where_to_look_next(facts: list[dict]) -> str:
    topics = Counter(topic for fact in facts for topic in fact["topics"])
    if not topics:
        return "Not it? Try other words, or an empty query for the newest."
    names = ", ".join(topic for topic, _ in topics.most_common(MOST_TOPICS_SHOWN))
    return f"Not it? Search one of these topics: {names}. If the two closest do not show it, it is not saved."


# conversations that are only known by their number get made-up ids. They follow from the words, so taking the same file in again adds nothing
def made_up_sightings(row: dict, known: list[str]) -> Iterator[tuple[str, str]]:
    mark = hashlib.sha256(json.dumps([plain_words(row.get("word") or ""), plain_words(row["text"])]).encode()).hexdigest()[:12]
    chats = [*known, *(f"{MADE_UP}{mark}:{number}" for number in range(row["chats"] - len(known)))]
    for number, chat in enumerate(chats):
        yield chat, row["first"] if number == 0 and len(chats) > 1 else row["last"]


def with_the_id_of_another(rows: list[dict]) -> list[dict]:
    seen: set[str] = set()
    return [row for row in rows if row["id"] in seen or seen.add(row["id"])]


def take_in_old_files(db: sqlite3.Connection) -> None:
    read, projects = old_files.chats_read(), old_files.projects()
    rows = [(row, None) for row in [*old_files.statements(), *old_files.words()]] + [(fact, project["key"]) for project in projects for fact in project["facts"]]
    for row in with_the_id_of_another([row for row, _ in rows]):
        row["id"] = secrets.token_hex(4)
    db.executemany("INSERT INTO conversations (chat, turns_read, size, state) VALUES (?, ?, ?, ?)",
                   ((chat, row["read"], row["size"], "read" if row["size"] >= 0 else "part read") for chat, row in read.items()))
    db.executemany("INSERT INTO projects (key, name) VALUES (?, ?)", ((project["key"], project["name"]) for project in projects))
    groups: dict[tuple, str] = {}
    for row, project in rows:
        new = {"word": "", "when": "", "except": "", **row}
        group = groups.setdefault(tuple(meaning_words(new["word"]) or plain_words(new["word"])) or (row["id"],), row["id"])
        add_memory(db, new, project, group, row["id"])
        add_topics(db, row["id"], row.get("topics") or [])
        known = [chat for chat, one in read.items() if row["id"].split("-")[0] in (one.get("counted") or [])]
        for chat, day in made_up_sightings(row, known):
            add_sighting(db, row["id"], f"{LIVE}{chat}" if row.get("is_claimed") else chat, given_time(day), row["basis"], project)
        if row["answer"]:
            db.execute("UPDATE memories SET answer = ?, answered_at = ? WHERE id = ?", (row["answer"], now(), row["id"]))
    names = {row["id"] for row, _ in rows}
    for row, project in rows:
        if project and row.get("replaced_by") in names:
            join_rivals(db, row["id"], row["replaced_by"])


def rows_to_import(given: object) -> Iterator[tuple[str, dict]]:
    lists = {name: given[name] for name in ("statements", "words") if name in given} if isinstance(given, dict) else {}
    if not lists or not all(isinstance(rows, list) for rows in lists.values()):
        raise Problem('It has no list named "statements" or "words".')
    for number, row in enumerate(lists.get("statements", []), 1):
        row = row if isinstance(row, dict) else {}
        yield f"Statement {number}", {**row, "kind": row.get("kind") if row.get("kind") in ABOUT else ABOUT[0], "basis": {"noticed": "shown"}.get(row.get("basis"), row.get("basis") or "said")}
    for number, row in enumerate(lists.get("words", []), 1):
        meanings = row.get("meanings") if isinstance(row, dict) else None
        for meaning in meanings if isinstance(meanings, list) and meanings else [None]:
            yield f"Word {number}", {**(row if isinstance(row, dict) else {}), "kind": "word", "basis": "hinted", "text": meaning}


def import_file(path: Path) -> tuple[int, int, list[str]]:
    try:
        given = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as error:
        raise Problem(f"{path} is not a JSON file ({error}).") from error
    added, repeated, refused = 0, 0, []
    with changing() as (db, _):
        for label, row in rows_to_import(given):
            try:
                is_new = import_row(db, row) == "new"
            except ValueError as error:
                refused.append(f"{label}. {error}")
                continue
            added, repeated = added + is_new, repeated + (not is_new)
    return added, repeated, refused


def import_row(db: sqlite3.Connection, row: dict) -> str:
    checked_memory(row)
    chats = row.get("chats") or 1
    if not old_files.is_number(chats) or not 1 <= chats <= 1000:
        raise Problem("Not saved: chats must be a whole number.")
    today = date.today().isoformat()
    dates = {part: given_time(row.get(part) or today) for part in ("first", "last")}
    results = [record(db, chat, {**row, "date": said_at, "same_as": None, "against": None}, None)[0]
               for chat, said_at in made_up_sightings({**row, **dates, "chats": chats}, [])]
    return results[0]


def erase_everything() -> None:
    with one_at_a_time():
        if database_file().is_file():
            erase_database()
        for path in [home() / "map.json", *home().glob("yaana-before-version-*.db"), home() / "yaana.db.tmp", *old_files.all_files(), *old_files.put_away_files()]:
            path.unlink(missing_ok=True)


def erase_database() -> None:
    try:
        with closing(connect(changes=True)) as db:
            db.executescript("BEGIN IMMEDIATE; DELETE FROM topics; DELETE FROM days; DELETE FROM sightings; DELETE FROM events; DELETE FROM memories; "
                             "DELETE FROM conversations; DELETE FROM readings; DELETE FROM projects; COMMIT; VACUUM;")
    except (sqlite3.DatabaseError, Problem) as error:
        if isinstance(error, sqlite3.OperationalError):
            raise plain_problem(error) from error
        # a damaged database cannot be emptied, only deleted
        database_file().unlink()
