import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from tests.helpers import HIDDEN, WithHome
from yaana.assistant import tools
from yaana.memory import check, store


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
        for kind in store.FACTS:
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
