import json
import unittest
from unittest import mock

from tests.helpers import WithHome
from yaana.memory import store


class Facts(WithHome):
    def setUp(self):
        super().setUp()
        change = mock.patch.object(store, "DAYS_FOR_A_FACT", 3)
        change.start()
        self.addCleanup(change.stop)
        self.other = self.top / "other"
        self.other.mkdir()

    def scope(self, text):
        return self.row(text)["scope"]

    def test_three_days_make_a_fact(self):
        for day, scope in ((1, "learning"), (2, "learning"), (3, "project")):
            self.see(f"chat {day}", "Asks for the cause", "said", day)
            self.assertEqual((self.scope("Asks for the cause"), self.row("Asks for the cause")["days"]), (scope, day))
        self.assertIn("In this project only:\n- Asks for the cause.", self.told())
        self.assertEqual(store.context_text(), "")

    def test_many_conversations_on_one_day_are_one_day(self):
        for number in range(9):
            self.see(f"chat {number}", "Asks for the cause", "said")
        self.assertEqual(self.scope("Asks for the cause"), "learning")

    def test_one_conversation_over_three_days_is_enough_when_it_is_sure(self):
        for day in (1, 2, 3):
            self.see("long", "Asks for the cause", "said", day)
            self.see("long", "Likes tabs", "hinted", day)
        self.assertEqual((self.scope("Asks for the cause"), self.row("Asks for the cause")["chats"]), ("project", 1))
        self.assertEqual(self.scope("Likes tabs"), "learning")

    def test_days_in_two_projects_do_not_add_up(self):
        self.see_for_days("Asks for the cause", (1, 2))
        self.see_for_days("Asks for the cause", (3, 4), folder=str(self.other))
        self.assertEqual(self.scope("Asks for the cause"), "learning")

    def test_a_fact_seen_in_another_project_is_on_trial_and_then_global(self):
        self.see_for_days("Asks for the cause")
        self.see("x", "Asks for the cause", "hinted", 4, folder=str(self.other))
        self.assertEqual(self.scope("Asks for the cause"), "trial")
        self.assertIn("Probably true in every project, seen outside one project only once:\n- Asks for the cause.", store.context_text())
        self.see("x", "Asks for the cause", "hinted", 5, folder=str(self.other))
        self.assertEqual(self.scope("Asks for the cause"), "global")
        self.assertIn("to act.\n- Asks for the cause.", store.context_text())

    def test_actions_and_what_is_being_built_never_leave_their_project(self):
        for kind in store.KINDS:
            for folder in (self.project, self.other):
                self.see_for_days(f"Plan the {kind} first", kind=kind, folder=str(folder))
        rows = store.memories()
        self.assertEqual((len(rows), {row["scope"] for row in rows}), (2 * len(store.KINDS), {"project"}))
        self.assertEqual(store.context_text(), "")

    def test_the_users_answer_does_not_wait_for_days(self):
        self.see("a", "Asks for the cause")
        store.answer([self.row("Asks for the cause")["id"]], "right")
        self.assertEqual(self.scope("Asks for the cause"), "project")

    def test_what_an_assistant_saves_counts_only_with_the_users_own_messages(self):
        for day in (1, 2, 3, 4):
            with mock.patch.object(store, "now", lambda day=day: f"2026-01-0{day}T10:00:00.000Z"):
                self.assertRegex(store.save_fact(f"s{day}", str(self.project), "limit", "Works offline"), "^Saved as")
        self.assertEqual((self.scope("Works offline"), self.row("Works offline")["days"]), ("learning", 0))
        self.see_for_days("Works offline", kind="limit")
        self.assertIn("Works offline", store.search_facts(str(self.project), "offline"))

    def test_only_the_users_own_file_does_not_wait(self):
        path = self.top / "mine.json"
        path.write_text(json.dumps({"statements": [{"text": "Prefers tables", "kind": "view"}, {"text": "Likes tabs", "basis": "hinted"}]}), encoding="utf-8")
        store.import_file(path)
        self.assertEqual((self.scope("Prefers tables"), self.row("Prefers tables")["kind"], self.scope("Likes tabs")), ("global", "view", "learning"))

    def test_the_type_follows_the_last_clear_sign(self):
        self.see("a", "Prefers tables", "said", 1)
        self.see("b", "Prefers tables", "said", 2, kind="view", same_as=self.row("Prefers tables")["id"])
        self.assertEqual([row["kind"] for row in store.memories()], ["view"])

    def test_joined_projects_count_as_one_until_split(self):
        self.see_for_days("Asks for the cause", (1, 2))
        self.see("x", "Asks for the cause", "said", 3, folder=str(self.other))
        self.see("x", "Works offline", "said", 3, kind="limit", folder=str(self.other))
        name = store.project_names()[store.project_key(str(self.project))]
        for given in (("other", "other"), ("gone", name), ("other", "gone")):
            self.assertEqual(self.yaana("join", *given).returncode, 1, given)
        self.assertEqual(self.yaana("join", "other", name).returncode, 0)
        self.assertEqual(self.yaana("join", name, "other").returncode, 1)
        self.assertEqual(self.scope("Asks for the cause"), "project")
        self.assertEqual(self.row("Works offline")["project"], store.project_key(str(self.project)))
        self.assertEqual(store.project_key(str(self.other)), store.project_key(str(self.project)))
        self.assertEqual(list(store.project_names().values()), [name])
        self.assertEqual(self.yaana("split", str(self.other)).returncode, 0)
        self.assertEqual(self.scope("Asks for the cause"), "learning")
        self.assertEqual(len(store.project_names()), 2)

    def test_what_shares_words_is_known_however_old_it_is(self):
        self.see("a", "Checks the invoices twice", day=1)
        for number in range(9):
            self.see(f"chat {number}", f"Likes choice {number}", day=2)
        known = store.known_memories(str(self.project), "look at the invoices again", most=4)
        self.assertEqual((len(known), known[0]["text"]), (4, "Checks the invoices twice"))
        self.assertNotIn("Checks", str(store.known_memories(str(self.project), most=4)))


if __name__ == "__main__":
    unittest.main()
