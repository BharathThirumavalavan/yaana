import json
import unittest
from unittest import mock

from tests.helpers import WithHome
from yaana.learning import confirm
from yaana.memory import store


class Confirm(WithHome):
    text = "Asks for the cause"

    def setUp(self):
        super().setUp()
        change = mock.patch.object(store, "DAYS_FOR_A_FACT", 3)
        change.start()
        self.addCleanup(change.stop)
        self.said = [self.message(day, f"what is the cause {day}") for day in (1, 2, 3)] + [self.message(9, "forget the cause, just fix it")]

    def message(self, day, text):
        return {"chat": f"chat {day}", "project": store.project_key(str(self.project)), "when": f"2026-01-{day:02}T10:00:00Z", "text": text}

    # "answer" gets the case as Claude sees it
    def confirm(self, answer, what=store.BECAME_USED):
        self.sent = []

        def ask(prompt):
            self.sent += json.loads(prompt.split("The cases:\n")[1])
            return {"cases": [{"id": case["id"], **answer(case)} for case in self.sent]}
        events = [{"memory": self.row(self.text)["id"], "what": what}]
        with mock.patch.object(confirm, "all_said", lambda: self.said):
            return confirm.confirm(events, None, ask, [])

    def shown(self, case, *days):
        return [one["id"] for one in case["said"] if int(one["day"][-2:]) in days]

    def test_a_fact_that_holds_stays_as_it_is(self):
        self.see_for_days(self.text)
        self.assertEqual(self.confirm(lambda case: {"text": f"{self.text}.", "shown": self.shown(case, 1, 2, 3)}), [])
        self.assertEqual((self.row(self.text)["days"], self.row(self.text)["used"]), (3, True))
        self.assertEqual(([one["day"][-2:] for one in self.sent[0]["said"]], [one["text"] for one in self.sent[0]["other"]]),
                         (["01", "02", "03"], ["forget the cause, just fix it"]))

    def test_a_day_that_does_not_show_it_no_longer_counts(self):
        self.see_for_days(self.text)
        self.confirm(lambda case: {"text": self.text, "shown": self.shown(case, 1, 3)})
        self.assertEqual((self.row(self.text)["days"], self.row(self.text)["used"]), (2, False))
        self.see("chat 4", self.text, "said", 4)
        self.assertTrue(self.row(self.text)["used"])

    def test_a_fact_that_says_too_much_is_narrowed(self):
        self.see_for_days(self.text, when="Always")
        self.confirm(lambda case: {"text": "Asks for the cause. Except: They want a quick fix", "shown": self.shown(case, 1, 2, 3)})
        row, = store.memories()
        self.assertEqual((row["text"], row["when"], row["used"]), ("Asks for the cause. Except: They want a quick fix", "", True))

    def test_nothing_that_lasts_leaves_no_days(self):
        self.see_for_days(self.text)
        self.confirm(lambda case: {"text": "", "shown": self.shown(case, 1, 2, 3)})
        self.assertEqual(self.row(self.text)["days"], 0)

    def test_only_what_just_became_a_fact_is_looked_at(self):
        self.see_for_days(self.text)
        self.confirm(None, store.FIRST_SEEN)
        store.answer([self.row(self.text)["id"]], "right")
        self.confirm(None)
        self.assertEqual(self.sent, [])

    def test_an_answer_that_is_missing_changes_nothing(self):
        self.see_for_days(self.text)
        with self.assertRaises(confirm.BadReply):
            self.confirm(lambda case: {})
        self.assertTrue(self.row(self.text)["used"])


if __name__ == "__main__":
    unittest.main()
