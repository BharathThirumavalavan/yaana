import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from unittest import mock

from tests.helpers import WithHome, YAANA
from yaana.assistant import tools
from yaana.learning import journal
from yaana.memory import schema, store


class OldFiles(WithHome):
    def write(self, name, content):
        path = store.home() / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def statement(self, text, **more):
        return {"id": text[-3:], "text": text, "when": "", "except": "", "basis": "noticed", "chats": 1, "first": "2026-01-01", "last": "2026-01-05",
                "answer": "waiting", **more}

    def word_row(self, name, **more):
        return {"id": name, "word": name, "meanings": ["put aside", "thrown away"], "picked": None, "chats": 1, "first": "2026-01-01", "last": "2026-01-02",
                "answer": "waiting", **more}

    def fill(self):
        fact = {"kind": "decision", "said_on": "2026-01-03", "ended_on": None, "replaced_by": None, "waiting": False}
        return [self.write("about-you.json", {"statements": [
                    self.statement("Likes one", chats=3, topics=["counting"]), self.statement("Likes two", basis="said"), self.statement("Likes three", chats=2),
                    self.statement("Likes four", answer="right"), self.statement("Likes five", answer="sometimes"), self.statement("Likes six", chats=8, answer="wrong")]}),
                self.write("words.json", {"words": [self.word_row("open"), self.word_row("picked", picked=1, answer="right"), self.word_row("none", chats=6, answer="wrong")]}),
                self.write("projects/demo.json", {"name": "Demo", "facts": [
                    {**fact, "id": "new", "text": "Exports are PDF files"}, {**fact, "id": "old", "text": "Exports are pictures", "replaced_by": "new"}]}),
                self.write("read.json", {"chat one": {"read": 5, "size": 9, "counted": ["one"]}})]

    def test_everything_moves_once_and_stays_as_a_backup(self):
        before = {path: path.read_bytes() for path in self.fill()}
        rows = {row["id"]: row for row in store.memories()}
        self.assertEqual({name: (row["confidence"], row["used"], row["chats"]) for name, row in rows.items() if not row["word"]}, {
            "one": (91, True, 3), "two": (55, False, 1), "ree": (80, False, 2), "our": (100, True, 1), "ive": (100, True, 1), "six": (0, False, 8),
            "new": (90, True, 1), "old": (9, False, 1)})
        self.assertEqual((rows["one"]["first"], rows["one"]["last"], rows["one"]["topics"]), ("2026-01-01", "2026-01-05", ["counting"]))
        self.assertEqual((rows["old"]["replaced_by"], store.project_names()), ("new", {"demo": "Demo"}))
        self.assertEqual({(row["word"], row["text"]): (row["used"], row["answer"]) for row in rows.values() if row["word"]}, {
            ("open", "put aside"): (False, None), ("open", "thrown away"): (False, None), ("picked", "put aside"): (False, None),
            ("picked", "thrown away"): (True, "right"), ("none", "put aside"): (False, "wrong"), ("none", "thrown away"): (False, "wrong")})
        row = journal.conversations()["chat one"]
        self.assertEqual((row["turns_read"], row["size"], row["state"]), (5, 9, "read"))
        self.assertEqual(self.see("chat one", "Likes one", "shown"), "known")
        kept = {store.home() / "before-database" / path.relative_to(store.home()): content for path, content in before.items()}
        self.assertEqual({path: path.read_bytes() for path in kept}, kept)
        self.assertFalse([path for path in before if path.exists()])
        self.assertEqual(len(store.memories()), len(rows))
        store.erase_everything()
        self.assertEqual((store.memories(), [path for path in kept if path.exists()]), ([], []))

    def test_a_damaged_old_file_stops_the_move(self):
        self.fill()
        for damage in ('{"statements": [', '{"statements": [{"id": 1}]}', "[]", ""):
            path = self.write("about-you.json", damage)
            for action in (store.memories, lambda: self.see("a", "Likes tabs")):
                with self.assertRaisesRegex(store.Problem, "about-you.json.*damaged|damaged.*about-you.json"):
                    action()
            self.assertEqual((path.read_text(encoding="utf-8"), store.database_file().exists()), (damage, False))
        self.fill()
        self.assertEqual(self.sure("Likes one"), (91, True))

    def test_what_an_assistant_only_claimed_is_still_learning(self):
        self.write("about-you.json", {"statements": [self.statement("Likes one", basis="said", chats=9), self.statement("Likes two", basis="said", answer="right")]})
        fact = {"kind": "decision", "said_on": "2026-01-03", "replaced_by": None}
        self.write("projects/demo.json", {"name": "Demo", "facts": [{**fact, "id": "a", "text": "Exports are PDF files", "waiting": True}, {**fact, "id": "b", "text": "Runs offline"}]})
        self.assertEqual({row["text"]: row["used"] for row in store.memories()},
                         {"Likes one": False, "Likes two": True, "Exports are PDF files": False, "Runs offline": True})
        self.see("a chat", "Likes one", "said")
        self.assertTrue(self.row("Likes one")["used"])

    def test_a_lost_database_never_brings_back_what_was_removed(self):
        self.fill()
        store.answer([self.row("Likes four")["id"]], "wrong")
        store.database_file().rename(store.home() / "damaged.db")
        self.assertEqual(store.memories(), [])
        self.see("a", "Likes tabs")
        self.assertEqual([row["text"] for row in store.memories()], ["Likes tabs"])

    def test_odd_counts_and_double_ids_do_no_harm(self):
        self.write("about-you.json", {"statements": [self.statement("Likes one", chats=0), self.statement("Likes none", id="one", chats=-1), self.statement("Likes many", chats=3_000_000)]})
        self.assertEqual({row["text"]: row["chats"] for row in store.memories()}, {"Likes one": 1, "Likes none": 1, "Likes many": 1000})

    def test_programs_moving_at_once(self):
        self.fill()
        running = [subprocess.Popen([sys.executable, "-c", "from yaana.memory import store; print(len(store.memories()))"], cwd=YAANA.parent, stdout=subprocess.PIPE) for _ in range(5)]
        self.assertEqual({program.communicate(timeout=60)[0].strip() for program in running}, {b"14"})


class Database(WithHome):
    def test_a_folder_that_cannot_be_used_is_a_plain_problem(self):
        (store.home() / "lock.db").mkdir(parents=True)
        with self.assertRaisesRegex(store.Problem, "Nothing could be read or saved"):
            self.see("a", "Likes tabs")

    def test_a_locked_database_says_so(self):
        self.see("a", "Prefers tea", "said")
        with closing(sqlite3.connect(store.database_file(), isolation_level=None)) as other, mock.patch.object(store, "READ_WAIT_SECONDS", 0.1):
            other.execute("BEGIN EXCLUSIVE")
            with self.assertRaisesRegex(store.Problem, "another Yaana is using it"):
                store.memories()
        self.assertEqual(self.sure("Prefers tea"), (90, True))

    def test_programs_writing_at_once_lose_nothing(self):
        code = ("import sys\nfrom yaana.memory import store\nfor n in range(15):\n"
                "  store.save_fact(sys.argv[2], sys.argv[1], 'decision', f'Choice {sys.argv[2]} {n}')\n"
                "  store.record_sighting(sys.argv[2], {'kind': 'want', 'text': f'Likes choice {sys.argv[2]} {n}', 'basis': 'said'})\n"
                "  store.record_sighting(sys.argv[2], {'kind': 'want', 'text': 'Prefers tea', 'basis': 'hinted'})\n")
        running = [subprocess.Popen([sys.executable, "-c", code, str(self.project), name], cwd=YAANA.parent, stderr=subprocess.PIPE)
                   for name in ("red", "green", "blue", "grey")]
        for program in running:
            self.assertEqual(program.communicate(timeout=60)[1], b"")
        self.assertEqual((len(self.facts()), len(store.memories()), self.sure("Prefers tea")), (60, 121, (91, True)))
        self.assertEqual(list(store.home().rglob("*.tmp")), [])

    def test_a_damaged_database_is_reported_and_left(self):
        self.see("a", "Prefers short answers", "said")
        whole = store.database_file().read_bytes()
        for damage in (b"", b"not a database" * 99, whole[:1500], whole[:4096] + b"\xff" * (len(whole) - 4096)):
            store.database_file().write_bytes(damage)
            for action in (store.memories, lambda: self.see("b", "Likes tabs")):
                with self.assertRaisesRegex(store.Problem, "damaged"):
                    action()
            self.assertEqual(store.database_file().read_bytes(), damage)
        answer = json.loads(self.yaana("context", "--folder", ".").stdout)
        self.assertEqual(answer["text"], "")
        self.assertIn("damaged", answer["problem"])
        self.assertEqual(self.yaana("status").returncode, 1)
        server = tools.ToolServer(str(self.project), True)
        self.assertIn("damaged", server.answer("initialize", {})["instructions"])
        self.assertTrue(server.tool_result("about_user", {})["isError"])
        store.erase_everything()
        self.assertEqual(store.memories(), [])

    def test_a_newer_database_is_left_alone(self):
        self.see("a", "Prefers tea", "said")
        with closing(sqlite3.connect(store.database_file())) as db:
            db.execute(f"PRAGMA user_version = {schema.VERSION + 1}")
        before = store.database_file().read_bytes()
        with self.assertRaisesRegex(store.Problem, "newer Yaana"):
            self.see("b", "Prefers tea", "said")
        self.assertEqual(store.database_file().read_bytes(), before)

    def test_erased_words_are_not_left_in_the_file(self):
        self.see("a", "Prefers elderflower", "said")
        self.assertIn(b"elderflower", store.database_file().read_bytes())
        store.erase_everything()
        self.assertNotIn(b"elderflower", b"".join(path.read_bytes() for path in store.home().rglob("*") if path.is_file()))


class Upgrade(WithHome):
    def old_database(self):
        self.see("a", "Prefers tea", "said")
        self.see("a", "Prefers coffee")
        self.word("a", "put aside for later")
        store.answer([self.row("put aside for later")["id"]], "right")
        store.answer([self.row("Prefers coffee")["id"]], "wrong")
        rows = store.memories()
        with closing(sqlite3.connect(store.database_file(), isolation_level=None)) as db:
            # these are the kinds as they were called then
            db.execute("UPDATE memories SET kind = 'preference' WHERE kind = 'want'")
            kept = {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in ("memories", "topics")}
            kept["projects"] = db.execute("SELECT key, name FROM projects").fetchall()
            kept["sightings"] = db.execute("SELECT place, memory, chat, said_at, basis FROM sightings").fetchall()
        store.database_file().unlink()
        with closing(sqlite3.connect(store.database_file(), isolation_level=None)) as db:
            schema.run_all(db, schema.FIRST_TABLES)
            for table, lines in kept.items():
                for line in lines:
                    db.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(line))})", line)
            db.execute("INSERT INTO conversations VALUES ('claude-code:x', 4, 90), ('claude-code:y', 2, -1)")
            db.execute("PRAGMA user_version = 1")
        return rows

    def test_everything_moves_over_with_a_backup_and_only_once(self):
        rows = self.old_database()
        before = store.database_file().read_bytes()
        # an old database does not say in which project something about the user showed, so it counts for every project
        self.assertEqual(store.memories(), [{**row, "home": "", "scope": "global" if row["used"] else "learning"} for row in rows])
        self.assertEqual({name: (row["turns_read"], row["state"]) for name, row in journal.conversations().items()},
                         {"claude-code:x": (4, "read"), "claude-code:y": (2, "part read")})
        self.assertEqual([event["what"] for event in journal.history()[0]], ["first seen"] * 3 + ["marked wrong", "answered right"])
        backup = schema.backup_of(store.database_file())
        self.assertEqual(schema.version_of(backup), 1)
        self.assertEqual(len(backup.read_bytes()), len(before))
        after = store.database_file().read_bytes()
        store.memories()
        self.assertEqual(store.database_file().read_bytes(), after)
        store.erase_everything()
        self.assertFalse(backup.exists())

    def test_a_move_that_fails_changes_nothing(self):
        self.old_database()
        before = store.database_file().read_bytes()
        with mock.patch.object(schema, "KNOWN_HISTORY", "INSERT INTO nowhere VALUES (1)"), self.assertRaises(store.Problem):
            store.memories()
        self.assertEqual(store.database_file().read_bytes(), before)
        self.assertEqual(len(store.memories()), 3)

    def test_programs_upgrading_at_once(self):
        self.old_database()
        running = [subprocess.Popen([sys.executable, "-c", "from yaana.memory import store; print(len(store.memories()))"], cwd=YAANA.parent, stdout=subprocess.PIPE) for _ in range(5)]
        self.assertEqual({program.communicate(timeout=60)[0].strip() for program in running}, {b"3"})
