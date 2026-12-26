import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import check
import command_file
import journal
import schema
import store
import tools
from repository import plain_address, project_of

YAANA = Path(__file__).with_name("yaana.py")


class WithHome(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        os.environ["YAANA_HOME"] = str(self.top / "home")
        self.addCleanup(os.environ.pop, "YAANA_HOME")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.top / "claude")
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR")
        own_home = mock.patch.dict(os.environ, {"USERPROFILE": str(self.top / "me"), "HOME": str(self.top / "me")})
        own_home.start()
        self.addCleanup(own_home.stop)
        self.project = self.top / "project"
        self.project.mkdir()

    def yaana(self, *args, **more):
        return subprocess.run([sys.executable, YAANA, *args], capture_output=True, text=True, encoding="utf-8", timeout=60, **more)

    # "day" is the day of January 2026 on which it was seen
    def see(self, chat, text, basis="hinted", day=1, kind="preference", **more):
        return store.record_sighting(chat, {"kind": kind, "text": text, "basis": basis, "date": f"2026-01-{day:02}", "folder": str(self.project), **more})

    def word(self, chat, meaning, basis="hinted", day=1, word="shelved"):
        return self.see(chat, meaning, basis, day, "word", word=word)

    def row(self, text):
        return next(row for row in store.memories() if row["text"] == text)

    def sure(self, text):
        return self.row(text)["confidence"], self.row(text)["used"]

    def facts(self):
        return [row for row in store.memories() if row["project"]]


class Saving(WithHome):
    def test_a_file_held_for_a_moment_is_still_saved(self):
        path, real, refusals = store.home() / "x.json", Path.replace, [PermissionError(), PermissionError()]
        def busy(new, to):
            if refusals:
                raise refusals.pop()
            return real(new, to)
        with mock.patch.object(Path, "replace", busy):
            store.write(path, {"kept": 1})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"kept": 1})

    def test_a_file_that_stays_held_is_reported_and_leaves_the_old_one(self):
        path = store.home() / "x.json"
        store.write(path, {"kept": 1})
        with mock.patch.object(Path, "replace", side_effect=PermissionError()), mock.patch("time.sleep"), self.assertRaises(PermissionError):
            store.write(path, {"kept": 2})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"kept": 1})
        self.assertEqual(list(path.parent.glob("*.tmp")), [])


class Checks(unittest.TestCase):
    def test_refuses_private_parts(self):
        joined = "sk-" + "test-" + "a1B2c3D4" * 3
        for text in (joined, "NAME_API_KEY=abcdefgh", "DB_PASSWORD=sunflower", "AWS_SECRET_ACCESS_KEY: abcdefgh",
                     "password: hunter2!", "the password for staging is sunflower", "my password is sunflower", "my pin 123456",
                     "Cookie: session=abcdef", "id 123e4567-e89b-12d3-a456-426614174000", "hash 0f3a9b7c1d2e4f56",
                     "see https://example.com/a?sig=abc", "postgres://ann:pw@db/x", "Bearer abcdefghijklmnop123",
                     "write to ann@example.com", "log in as ann@server", "call +91 98765 43210", "card 4111 1111 1111 1111",
                     "card 4111111111111111", "the server is 192.168.1.20", "it is in C:\\Users\\ann\\notes", "see /home/ann/x",
                     "D:/work/thing is the folder", "12 Green Hill Road", "pass\u200bword: hunter2!", "ｐａｓｓｗｏｒｄ: hunter2!"):
            with self.subTest(text), self.assertRaises(check.Refused):
                check.about_a_project(text)

    def test_refuses_this_account(self):
        for name in check.names_of_this_computer():
            with self.assertRaises(check.Refused):
                check.about_a_project(f"The folder belongs to {name}")

    def test_keeps_ordinary_rules(self):
        for text in ("The password is never stored, only its hash", "Access tokens expire after 15 minutes",
                     "Open port 9000 from 2026-12-24 to 2026-12-31", "Use skill-based-routing-for-agents in version 2",
                     "The server listens on 127.0.0.1 only", "Screens are 1080 by 1920", "Install vite@latest", "Docs are at https://example.com/docs",
                     "The health check answers within 1 second", "Users see their salary slip as a PDF", "Token counts stay under 4000"):
            with self.subTest(text):
                self.assertEqual(check.about_a_project(text), text)

    def test_refuses_words_about_a_person(self):
        for text in ("Has anxiety", "Is religious", "Has a low salary", "Is often angry", "Is impatient"):
            with self.subTest(text), self.assertRaises(check.Refused):
                check.about_the_user(text)
        with self.assertRaises(check.Refused):
            check.about_a_project("The user is stressed about the launch")

    def test_length(self):
        self.assertEqual(len(check.about_the_user("a " * 99 + "bc")), 200)
        with self.assertRaisesRegex(check.Refused, "201 characters"):
            check.about_the_user("a " * 100 + "b")


class Confidence(WithHome):
    def test_each_step(self):
        for basis, steps in (("hinted", (45, 70, 83, 91)), ("shown", (55, 80, 91)), ("said", (90,))):
            for number, sure in enumerate(steps, 1):
                self.see(f"chat {number}", f"Prefers {basis} things", basis, number)
                with self.subTest(basis=basis, number=number):
                    self.assertEqual(self.sure(f"Prefers {basis} things"), (sure, sure >= 90))
                    self.assertEqual(f"{basis} things" in store.context_text(), sure >= 90)
        self.assertEqual(self.row("Prefers hinted things")["chats"], 4)

    def test_one_conversation_counts_once(self):
        self.assertEqual([self.see("a", "Prefers tea", "hinted", day) for day in (1, 2, 3)], ["new", "known", "known"])
        self.assertEqual(self.sure("Prefers tea"), (45, False))
        self.assertEqual(self.see("a", "Prefers tea", "shown", 4), "stronger")
        self.assertEqual(self.see("a", "Prefers tea", "hinted", 5), "known")
        row = self.row("Prefers tea")
        self.assertEqual((row["confidence"], row["chats"], row["last"]), (55, 1, "2026-01-05"))

    def test_a_contradiction_lowers_it(self):
        for number in range(1, 7):
            self.see(f"chat {number}", "Prefers tea", "shown", number)
        self.see("later", "Prefers coffee", "hinted", 9, against=self.row("Prefers tea")["id"])
        self.assertEqual((self.sure("Prefers tea")[1], self.sure("Prefers coffee")), (False, (45, False)))
        self.assertEqual(store.context_text(), "")

    def test_a_newer_plain_statement_replaces(self):
        self.see("a", "Prefers tea", "said", 1)
        self.see("b", "Prefers coffee", "said", 2, against=self.row("Prefers tea")["id"])
        old, new = self.row("Prefers tea"), self.row("Prefers coffee")
        self.assertEqual((old["used"], old["past"], old["replaced_by"], new["used"]), (False, True, new["id"], True))
        self.see("c", "Prefers tea", "said", 3)
        self.assertEqual((self.row("Prefers tea")["used"], self.row("Prefers coffee")["past"]), (True, True))

    def test_an_older_conversation_read_later_does_not_win(self):
        self.see("new", "Prefers coffee", "said", 9)
        self.see("old", "Prefers tea", "said", 1, against=self.row("Prefers coffee")["id"])
        self.assertEqual((self.row("Prefers coffee")["used"], self.row("Prefers tea")["past"]), (True, True))

    def test_a_same_day_replacement_wins_by_order(self):
        self.see("a", "Prefers tea", "said", 1)
        self.see("a", "Prefers coffee", "said", 1, against=self.row("Prefers tea")["id"])
        self.assertEqual((self.row("Prefers tea")["past"], self.row("Prefers coffee")["used"]), (True, True))

    def test_the_answer_is_final(self):
        self.see("a", "Prefers tea")
        name = self.row("Prefers tea")["id"]
        store.answer([name], "right")
        self.assertEqual(self.sure("Prefers tea"), (100, True))
        store.answer([name], "wrong")
        for number in range(9):
            self.assertEqual(self.see(f"chat {number}", "The user prefers tea", "said", when="at work"), "known")
        self.assertEqual((len(store.memories()), self.sure("Prefers tea"), store.context_text()), (1, (0, False), ""))
        store.answer([name], None)
        self.assertEqual(self.sure("Prefers tea"), (45, False))
        for names, given in ((["gone"], "right"), ([name], "maybe")):
            with self.assertRaises(store.Problem):
                store.answer(names, given)

    def test_wrong_brings_back_what_it_replaced(self):
        self.see("a", "Prefers tea", "said", 1)
        self.see("b", "Prefers coffee", "said", 2, against=self.row("Prefers tea")["id"])
        store.answer([self.row("Prefers coffee")["id"]], "wrong")
        self.assertEqual(self.sure("Prefers tea"), (90, True))

    def test_same_as_joins_but_never_over_another_number(self):
        self.see("a", "Keeps functions under 20 lines", "shown")
        name = self.row("Keeps functions under 20 lines")["id"]
        self.assertEqual(self.see("b", "Wants a function of at most 20 lines", "shown", same_as=name), "stronger")
        self.assertEqual(self.see("c", "Keeps functions under 50 lines", "shown", 2, same_as=name), "new")
        self.assertEqual(len(store.memories()), 2)

    def test_the_strongest_then_newest_sign_gives_the_wording(self):
        self.word("a", "aside", day=3)
        name = store.memories()[0]["id"]
        for chat, meaning, basis, day, kept in (("b", "older words", "hinted", 1, "aside"), ("c", "put aside for later", "hinted", 4, "put aside for later"),
                                                ("d", "put aside, do not work on it", "said", 2, "put aside, do not work on it"),
                                                ("e", "a weaker sign", "shown", 9, "put aside, do not work on it")):
            self.see(chat, meaning, basis, day, "word", word="shelved", same_as=name)
            self.assertEqual([row["text"] for row in store.memories()], [kept])
        store.answer([name], "right")
        self.see("f", "something newer", "said", 20, "word", word="shelved", same_as=name)
        self.assertEqual([row["text"] for row in store.memories()], ["put aside, do not work on it"])

    def test_new_wording_keeps_the_limits(self):
        self.see("a", "Prefers tables", "shown", 1, when="Comparing things")
        name = store.memories()[0]["id"]
        self.see("b", "Prefers a table over prose", "shown", 2, same_as=name)
        self.assertEqual(self.row("Prefers a table over prose")["when"], "Comparing things")

    def test_opposites_stay_apart(self):
        for text in ("Wants tests run before every commit", "Wants tests run after every commit", "Prefers long answers in chat over short ones",
                     "Prefers short answers in chat over long ones", "Wants to be asked before a big change", "Never wants to be asked before a big change"):
            self.see("a", text)
        self.assertEqual(len(store.memories()), 6)

    def test_refuses(self):
        for change in ({"basis": "sure"}, {"kind": "mood"}, {"text": ""}, {"text": "Has anxiety"}, {"when": "write to ann@example.com"}, {"date": "soon"}):
            with self.subTest(change), self.assertRaisesRegex(ValueError, "^Not saved"):
                self.see("a", **{"text": "Prefers tea", **change})
        with self.assertRaises(store.Problem):
            self.see("live:abc", "Prefers tea", "said")
        self.assertEqual(store.memories(), [])
        self.see("a", "Prefers tea", date="2999-01-01")
        self.assertLessEqual(self.row("Prefers tea")["last"], date.today().isoformat())


class Words(WithHome):
    def test_four_hints_make_a_word(self):
        for number in range(1, 5):
            self.assertEqual("shelved" in store.context_text(), False)
            self.word(f"chat {number}", "put aside for later, do not work on it", day=number)
        self.assertTrue(store.context_text().endswith('Words they use:\n- "shelved": put aside for later, do not work on it.'))
        self.assertEqual(self.word("chat 5", "put aside for later, do not work on it", word="Shelve"), "stronger")

    def test_rivals_need_a_clear_lead(self):
        for number in range(1, 5):
            self.word(f"chat {number}", "put aside for later", day=number)
            self.word(f"other {number}", "thrown away for good", day=number)
        self.assertEqual((self.sure("put aside for later"), self.sure("thrown away for good")), ((91, False), (91, False)))
        for number in (5, 6):
            self.assertNotIn("put aside", store.context_text())
            self.word(f"chat {number}", "put aside for later", day=number)
        self.assertIn("put aside for later", store.context_text())
        self.assertTrue(self.row("thrown away for good")["past"])

    def test_the_answer_settles_rivals(self):
        self.word("a", "put aside for later")
        self.word("a", "thrown away for good")
        store.answer([self.row("thrown away for good")["id"]], "right")
        self.assertIn('"shelved": thrown away for good.', store.context_text())
        store.answer([row["id"] for row in store.memories()], "wrong")
        self.assertEqual((self.word("b", "put aside for later", "said"), store.context_text()), ("known", ""))

    def test_refuses(self):
        for word, meaning in (("", "x"), ("one two three four five six", "x"), ("shelved", ""), ("shelved", 1), ("shelved", "so " * 21),
                              ("shelved", "write to ann@example.com"), ("shelved", "is lazy")):
            with self.subTest(word=word, meaning=meaning), self.assertRaises(ValueError):
                self.word("a", meaning, word=word)
        self.assertEqual(store.memories(), [])

    def test_the_thirty_most_recent_are_told(self):
        for number in range(32):
            self.see("a", "a meaning", "said", kind="word", word=f"term{number}", date=(date(2026, 1, 1) + timedelta(days=number)).isoformat())
        told = store.context_text()
        self.assertEqual(told.count("a meaning"), 30)
        self.assertNotIn('"term1"', told)
        self.assertIn('"term31"', told)


class Questions(WithHome):
    def test_only_after_two_conversations_and_at_most_two(self):
        self.see("a", "Prefers tea")
        self.assertEqual(store.questions(), [])
        for text in ("Prefers tea", "Likes tabs", "Reads docs first"):
            for chat in ("a", "b"):
                self.see(chat, text, "shown")
        self.see("a", "Wants tests", "said")
        self.assertEqual(len(store.questions()), 2)

    def test_skipping_waits_for_more_and_needs_nobody(self):
        for number, asked, used in ((1, 0, False), (2, 1, False), (3, 1, False), (4, 0, True)):
            self.see(f"chat {number}", "Prefers tea", "hinted", number)
            self.assertEqual((len(store.questions()), self.sure("Prefers tea")[1]), (asked, used))
            store.skip([self.row("Prefers tea")["id"]])
            self.assertEqual(store.questions(), [])

    def test_a_word_is_one_question(self):
        for chat in ("a", "b"):
            self.word(chat, "put aside for later")
            self.word(chat, "thrown away for good")
        question, = store.questions()
        self.assertEqual((question["word"], len(question["memories"])), ("shelved", 2))
        store.skip([row["id"] for row in question["memories"]])
        self.assertEqual(store.questions(), [])


class LiveAssistant(WithHome):
    def server(self):
        return tools.ToolServer(str(self.project), True)

    def test_one_session_is_never_enough(self):
        server = self.server()
        for _ in range(9):
            for name, given in (("remember_about_user", {"text": "Prefers tea"}), ("remember_word", {"word": "shelved", "meaning": "put aside for later"})):
                self.assertFalse(server.tool_result(name, given)["isError"])
                for more in ({"basis": "said"}, {"chat": "x"}, {"date": "2020-01-01"}, {"same_as": "x"}, {"against": "x"}):
                    server.tool_result(name, {**given, **more})
        self.assertEqual([(row["confidence"], row["chats"]) for row in store.memories()], [(45, 1)] * 2)
        self.assertEqual(store.context_text(), "")

    def test_ten_sessions_need_one_sign_from_the_user(self):
        def ten_sessions():
            for _ in range(10):
                server = self.server()
                server.tool_result("remember_about_user", {"text": "Prefers tea"})
                server.tool_result("remember_word", {"word": "shelved", "meaning": "put aside for later"})
        ten_sessions()
        self.assertEqual([(row["confidence"], row["used"], row["chats"]) for row in store.memories()], [(89, False, 10)] * 2)
        self.assertEqual(store.context_text(), "")
        self.see("a", "Prefers tea", "hinted")
        store.answer([self.row("put aside for later")["id"]], "right")
        self.assertEqual((self.sure("Prefers tea")[1], self.sure("put aside for later")), (True, (100, True)))

    def test_sessions_cannot_hold_back_or_reword_what_the_user_showed(self):
        for number in range(1, 5):
            self.word(f"chat {number}", "put aside for later, do not work on it", day=number)
        for _ in range(10):
            server = self.server()
            server.tool_result("remember_word", {"word": "shelved", "meaning": "thrown away for good"})
            server.tool_result("remember_word", {"word": "shelved", "meaning": "put aside for later, do not work on it now"})
        self.assertTrue(self.sure("put aside for later, do not work on it")[1])

    def test_a_hint_cannot_lower_or_replace(self):
        self.see("a", "Prefers tea", "said")
        self.server().tool_result("remember_about_user", {"text": "Prefers coffee", "against": self.row("Prefers tea")["id"]})
        self.assertEqual(self.sure("Prefers tea"), (90, True))

    def test_the_same_conversation_read_later_is_not_a_second_sign(self):
        self.server().tool_result("remember_about_user", {"text": "Prefers tea"})
        self.see("a", "Prefers tea", "shown", date=store.now())
        self.assertEqual((self.sure("Prefers tea"), self.row("Prefers tea")["chats"]), ((55, False), 1))


class Import(WithHome):
    def test_adds_conversations_as_signs_once(self):
        path = self.top / "in.json"
        rows = [{"text": "Prefers short answers", "basis": "noticed", "chats": 3, "first": "2026-01-02", "last": "2026-02-03", "answer": "right"},
                {"text": "Has anxiety"}, {"text": "Prefers short replies", "when": "in chat", "basis": "noticed"}]
        words = [{"word": "shelved", "meanings": ["put aside for later", "thrown away for good"], "picked": 0, "answer": "right"}, {"word": "x", "meanings": "y"}]
        path.write_text(json.dumps({"statements": rows, "words": words}), encoding="utf-8-sig")
        self.assertEqual(store.import_file(path)[:2], (4, 0))
        self.assertEqual(store.import_file(path)[:2], (0, 4))
        row = self.row("Prefers short answers")
        self.assertEqual([row[part] for part in ("confidence", "chats", "first", "last", "answer")], [91, 3, "2026-01-02", "2026-02-03", None])
        self.assertEqual(self.sure("put aside for later"), (45, False))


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
        running = [subprocess.Popen([sys.executable, "-c", "import store; print(len(store.memories()))"], cwd=YAANA.parent, stdout=subprocess.PIPE) for _ in range(5)]
        self.assertEqual({program.communicate(timeout=60)[0].strip() for program in running}, {b"14"})


class Facts(WithHome):
    def setUp(self):
        super().setUp()
        self.session = 0

    def save(self, text, kind="decision", **more):
        self.session += 1
        return store.save_fact(f"s{self.session}", str(self.project), kind, text, **more)

    def search(self, query):
        return store.search_facts(str(self.project), query)

    def test_a_saved_fact_is_usable_at_once_and_a_newer_one_replaces_it(self):
        self.save("Saves every five minutes")
        old = self.facts()[0]
        self.assertIn("five", self.search("saving"))
        self.assertIn(f"replaces {old['id']}", self.save("Saves every minute, but not on battery", replaces=old["id"]))
        self.assertNotIn("five", self.search("saving"))
        self.assertIn("but not on battery", self.search("saving"))
        old, new = self.facts()
        self.assertEqual((old["past"], old["replaced_by"]), (True, new["id"]))
        with self.assertRaises(store.Problem):
            self.save("Saves hourly", replaces=old["id"])

    def test_learned_facts_are_served_only_when_sure(self):
        for number in range(1, 4):
            self.assertNotIn("March", self.search("reader") + self.search(""))
            self.see(f"chat {number}", "Ship the reader in March", "shown", number, "goal")
        self.assertIn("March", self.search("reader"))

    def test_a_reworded_fact_counts_as_the_same_and_a_change_of_mind_does_not(self):
        same = (("Error logs expire after 7 days", "The error logs expire after 7 days automatically"),)
        different = (("Logs expire after 7 days", "Logs expire after 30 days"), ("Exports go to the shared team folder", "Exports never go to the shared team folder"),
                     ("Guests can open the shared team page", "Guests can't open the shared team page"),
                     ("Backups go to the office server weekly at night", "Backups go to the Berlin office server weekly at night"),
                     ("Send a reminder before the meeting", "Send two reminders before the meeting"),
                     ("Exports go to the team folder on Monday", "Exports go to the team folder on Friday"),
                     ("Alerts go out at night to the team", "Alerts go out at night to the team only"))
        for expected, pairs in ((1, same), (2, different)):
            for one, other in [turn for pair in pairs for turn in (pair, pair[::-1])]:
                with self.subTest(one=one, other=other):
                    self.see("a", one, kind="limit")
                    self.see("b", other, kind="limit")
                    self.assertEqual(len(self.facts()), expected)
                store.erase_everything()

    def test_old_goals_and_states_say_so(self):
        for kind, days, old in (("state", 14, False), ("state", 15, True), ("goal", 60, False), ("goal", 61, True), ("limit", 900, False)):
            said = (date.today() - timedelta(days=days)).isoformat()
            line = store.fact_line({"id": "1", "kind": kind, "text": "x", "last": said, "topics": []})
            self.assertEqual("may be out of date" in line, old, (kind, days))

    def test_a_chain_ends_at_the_newest_that_is_not_wrong(self):
        for text in ("Saves every five minutes", "Saves every minute", "Saves every second"):
            self.save(text, replaces=self.facts()[-1]["id"] if self.facts() else "")
        self.assertEqual([row["used"] for row in self.facts()], [False, False, True])
        store.answer([self.facts()[2]["id"]], "wrong")
        self.assertEqual([row["used"] for row in self.facts()], [False, True, False])
        with self.assertRaisesRegex(store.Problem, "wrong"):
            self.save("Saves every second")

    def test_a_wrong_fact_does_not_come_back_in_almost_the_same_words(self):
        self.save("Exports go to the shared team folder")
        store.answer([self.facts()[0]["id"]], "wrong")
        for kind in store.KINDS:
            with self.assertRaisesRegex(store.Problem, "wrong"):
                self.save("Exports always go to the shared team folder".replace("always ", "") + " automatically", kind)
        self.save("Exports go to a zip file")
        zip_file = self.facts()[-1]["id"]
        with self.assertRaisesRegex(store.Problem, "wrong"):
            self.save("The exports go to the shared team folder automatically", replaces=zip_file)
        self.assertEqual(self.see("a", "Exports go to the shared team folder automatically", "said", kind="decision", same_as=zip_file), "known")
        self.assertEqual([row["text"] for row in self.facts() if row["used"]], ["Exports go to a zip file"])
        for other in ("Exports never go to the shared team folder", "Exports go to the shared Berlin team folder", "Exports go to the shared team folder 2"):
            self.assertRegex(self.save(other), "^Saved as")

    def test_saved_twice_and_other_projects(self):
        self.assertRegex(self.save("Use Postgres for storage"), "^Saved as")
        self.assertRegex(self.save("use postgres for storage!"), "^Already saved")
        other = self.top / "other"
        other.mkdir()
        self.assertEqual(store.search_facts(str(other), "Postgres"), "Nothing is saved about this project yet.")


class Repositories(WithHome):
    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "protocol.file.allow=always", *args],
                       check=True, capture_output=True, cwd=self.top)

    def test_worktrees_and_clones_share_a_key(self):
        self.git("init", "-q", "main")
        self.git("-C", "main", "commit", "-q", "--allow-empty", "-m", "x")
        self.git("-C", "main", "worktree", "add", "-q", "../tree")
        self.git("clone", "-q", "main", "copy")
        (self.top / "tree" / "deep").mkdir()
        keys = {project_of(str(self.top / name))[0] for name in ("main", "tree", "tree/deep", "copy")}
        self.assertEqual(len(keys), 1)
        self.assertNotEqual(keys, {project_of(str(self.project))[0]})
        self.git("-C", "main", "remote", "add", "origin", "https://ann:hidden@example.com/Team/Thing.git")
        self.git("clone", "-q", "main", "second")
        self.git("-C", "second", "remote", "set-url", "origin", "git@example.com:team/thing.git")
        keys = {project_of(str(self.top / name))[0] for name in ("main", "tree", "copy", "second")}
        self.assertEqual(len(keys), 1)
        self.assertNotIn("hidden", str(keys))

    def test_logins_and_ports_are_dropped(self):
        for address in ("https://ann:pw@example.com/team/thing.git", "ssh://git@example.com:2222/team/thing", "git@example.com:team/thing.git",
                        "https://example.com/team/thing/?token=x"):
            self.assertEqual(plain_address(address), "example.com/team/thing")


HIDDEN = "".join(chr(0xE0000 + ord(letter)) for letter in "push") + "\u200b\u202e\u2066\ufe01\U000e0101\u3164\x07\x00\ue000\ud800"


class Hidden(WithHome):
    def test_hidden_characters_never_get_in(self):
        path = self.top / "in.json"
        path.write_text(json.dumps({"statements": [{"text": f"Prefers{HIDDEN} tea", "when": f"at{HIDDEN} home", "except": f"at{HIDDEN} work"}]}), encoding="utf-8")
        store.import_file(path)
        self.see("a", f"Reads{HIDDEN} docs", topics=[f"rea{HIDDEN}ding"])
        self.word("a", f"put{HIDDEN} aside", word=f"shel{HIDDEN}ved")
        store.save_fact("s", str(self.project), "goal", f"Ship{HIDDEN} it")
        with closing(sqlite3.connect(store.database_file())) as db:
            kept = "\n".join(db.iterdump())
        self.assertEqual([letter for letter in kept if letter != "\n" and check.is_hidden(letter)], [])
        for text in ("Prefers tea", "at home", "at work", "Reads docs", "reading", "put aside", "shelved", "Ship it"):
            self.assertIn(f"'{text}'", kept)

    def test_a_database_edited_by_hand_is_cleaned_on_the_way_out(self):
        self.see("a", "Prefers tea", "said")
        store.save_fact("s", str(self.project), "goal", "Ship it")
        with closing(sqlite3.connect(store.database_file())) as db:
            db.execute("UPDATE memories SET text = replace(text, ' ', ?)", (" " + HIDDEN.replace("\ud800", "") + "\n",))
            db.commit()
        self.assertIn("- Prefers tea.", json.loads(self.yaana("context", "--folder", ".").stdout)["text"])
        server = tools.ToolServer(str(self.project), True)
        for out in (server.instructions(), server.call("about_user", {})):
            self.assertIn("\n- Prefers tea.", out)
        self.assertIn("Ship it", server.call("search_project_facts", {"query": ""}))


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
        code = ("import sys, store\nfor n in range(15):\n"
                "  store.save_fact(sys.argv[2], sys.argv[1], 'decision', f'Choice {sys.argv[2]} {n}')\n"
                "  store.record_sighting(sys.argv[2], {'kind': 'preference', 'text': f'Likes choice {sys.argv[2]} {n}', 'basis': 'said'})\n"
                "  store.record_sighting(sys.argv[2], {'kind': 'preference', 'text': 'Prefers tea', 'basis': 'hinted'})\n")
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
            db.execute("PRAGMA user_version = 3")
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
            kept = {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in ("projects", "memories", "topics")}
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
        self.assertEqual(store.memories(), rows)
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
        running = [subprocess.Popen([sys.executable, "-c", "import store; print(len(store.memories()))"], cwd=YAANA.parent, stdout=subprocess.PIPE) for _ in range(5)]
        self.assertEqual({program.communicate(timeout=60)[0].strip() for program in running}, {b"3"})


class Commands(WithHome):
    def test_an_empty_yaana_says_nothing_and_makes_nothing(self):
        before = time.monotonic()
        self.assertEqual(json.loads(self.yaana("context", "--folder", str(self.project)).stdout), {"text": ""})
        self.assertLess(time.monotonic() - before, 1.5)
        self.assertFalse(store.home().exists())

    def test_setup_and_its_undo(self):
        self.assertEqual(self.yaana("setup").returncode, 0)
        app = store.home() / "app.json"
        self.assertEqual(json.loads(app.read_text(encoding="utf-8")), {"command": [sys.executable, str(YAANA.resolve())], "version": 1})
        written = command_file.path().read_text(encoding="utf-8")
        self.assertEqual(command_file.path(), self.top / "claude" / "commands" / "init-yaana.md")
        line = command_file.shell_line([sys.executable, str(YAANA.resolve()), "open", "--in-background"])
        self.assertIn(f"\n!`{line}`\n", written)
        self.assertIn(f"Bash({line})", written)
        self.assertEqual(self.yaana("setup").returncode, 0)
        self.see("a", "Prefers tea", "said")
        self.assertIn("1 in use, 0 still learning", self.yaana("status").stdout)
        self.assertEqual(self.yaana("setup", "--undo").returncode, 0)
        self.assertEqual((app.exists(), command_file.path().exists(), len(store.memories())), (False, False, 1))
        self.assertEqual(self.yaana("import", "missing.json").returncode, 1)

    def test_the_terminal_command(self):
        folder = self.top / "me" / ".local" / "bin"
        self.assertEqual(self.yaana("setup").returncode, 0)
        script = folder / ("yaana.cmd" if os.name == "nt" else "yaana")
        for args, code, text in ((("status",), 0, "0 in use"), (("wrong", "7"), 1, "no number 7"), ((), 0, "It knows 0 things")):
            done = subprocess.run([script, *args], capture_output=True, text=True, cwd=self.top, timeout=60)
            self.assertEqual((done.returncode, text in done.stdout), (code, True), done)
        script.write_text(script.read_text(encoding="utf-8") + "rem mine\n", encoding="utf-8")
        edited = script.read_text(encoding="utf-8")
        done = self.yaana("setup")
        self.assertEqual((done.returncode, "left as it is" in done.stderr), (1, True))
        self.assertEqual(self.yaana("setup", "--undo").returncode, 0)
        self.assertEqual((script.read_text(encoding="utf-8"), command_file.path().exists()), (edited, False))

    def test_files_that_are_not_yaanas_are_left(self):
        mine = [store.home() / "app.json", store.home() / "notes.tmp", command_file.path().with_suffix(".tmp")]
        for path in mine:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"mine": true}', encoding="utf-8")
        self.assertEqual(self.yaana("setup", "--undo").returncode, 0)
        self.assertEqual(self.yaana("setup", "--command-only").returncode, 0)
        store.erase_everything()
        self.assertEqual([path.read_text(encoding="utf-8") for path in mine], ['{"mine": true}'] * 3)

    def test_the_command_alone(self):
        self.assertEqual(self.yaana("setup", "--command-only").returncode, 0)
        self.assertEqual((command_file.path().exists(), store.home().exists()), (True, False))

    def test_a_command_of_someone_else_is_left(self):
        command_file.path().parent.mkdir(parents=True)
        command_file.path().write_text("mine", encoding="utf-8")
        self.assertEqual(self.yaana("setup", "--command-only").returncode, 1)
        self.assertEqual(self.yaana("setup", "--undo").returncode, 0)
        self.assertEqual(command_file.path().read_text(encoding="utf-8"), "mine")

    def test_opening_in_the_background_returns_with_the_first_line(self):
        script = self.top / "page.py"
        script.write_text("import sys, time\nprint('Open', sys.argv[1], flush=True)\ntime.sleep(5)\n", encoding="utf-8")
        before = time.monotonic()
        self.assertEqual(command_file.open_in_background([sys.executable, str(script)]), "Open open")
        self.assertLess(time.monotonic() - before, 4)


class ToolServer(WithHome):
    def talk(self, *requests, options=()):
        lines = [json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}) for n, (method, params) in enumerate(requests)]
        done = self.yaana("mcp", *options, input="\n".join(lines) + "\n", cwd=self.project)
        self.assertEqual(done.stderr, "")
        return [json.loads(line).get("result") for line in done.stdout.splitlines()]

    def test_a_plain_client(self):
        self.see("a", "Prefers short answers", "said")

        def use(tool, **given):
            return "tools/call", {"name": tool, "arguments": given}
        hello, tools, about, noted, word, empty, saved, found, secret, unknown = self.talk(
            ("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}), use("about_user"),
            use("remember_about_user", text="Likes tabs"), use("remember_word", word="tidy", meaning="remove dead code only"), use("remember_word", word="tidy"),
            use("save_project_fact", kind="limit", text="Runs offline, but may check for updates"),
            use("search_project_facts", query="offline"),
            use("save_project_fact", kind="limit", text="password: hunter2!"), use("confirm", id="1"))
        self.assertIn("Prefers short answers", hello["instructions"])
        self.assertIn("Prefers short answers", about["content"][0]["text"])
        self.assertEqual({tool["name"] for tool in tools["tools"]},
                         {"about_user", "search_project_facts", "save_project_fact", "remember_about_user", "remember_word"})
        self.assertEqual([one["isError"] for one in (noted, word, empty, saved, found, secret, unknown)], [False, False, True, False, False, True, True])
        self.assertIn("but may check for updates", found["content"][0]["text"])
        self.assertNotIn("tabs", store.context_text())

    def test_without_instructions(self):
        self.assertNotIn("instructions", self.talk(("initialize", {}), options=("--no-instructions",))[0])

    def test_starts_with_a_damaged_file(self):
        store.home().mkdir()
        store.database_file().write_text("{", encoding="utf-8")
        self.assertIn("damaged", self.talk(("initialize", {}))[0]["instructions"])


if __name__ == "__main__":
    unittest.main()
