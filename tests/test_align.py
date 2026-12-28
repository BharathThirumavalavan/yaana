import json
import unittest

from tests.helpers import WithHome
from yaana.learning import align
from yaana.memory import store


class Align(WithHome):
    piece = [{"n": 1, "who": "assistant", "text": "Shall I go on?"}, {"n": 2, "who": "user", "text": "tell me once it is all done"}]

    def seen(self, text="Say when the work is finished", kind="want", word="", **more):
        return {"kind": kind, "text": text, "when": "", "except": "", "word": word, "n": 2, "quote": "once it is all done", "same_as": "", "against": "", **more}

    def answer(self, **more):
        return {"shows": True, "lasting": True, "same": dict.fromkeys(align.PARTS, True), "same_as": "", "type": "want", **more}

    # "answer" gets the case as Claude sees it
    def align(self, found, answer, how=align.aligned, **more):
        self.sent = []

        def ask(prompt):
            cases = json.loads(prompt.split("The cases:\n")[1])
            self.sent += cases
            return {"cases": [{"id": case["id"], **answer(case)} for case in cases]}
        return how(found, self.piece, str(self.project), ask, **more)

    def known(self, case, text):
        return next(row["id"] for row in case["known"] if text in row["text"])

    def test_the_same_wish_in_other_words_is_the_known_one(self):
        self.see("a", "Notify the user at the end of a job", kind="view")
        one, = self.align([self.seen()], lambda case: self.answer(same_as=self.known(case, "Notify")))
        self.assertEqual((one["same_as"], one["kind"]), (self.row("Notify the user at the end of a job")["id"], "view"))
        self.assertEqual((self.sent[0]["before"], self.sent[0]["message"]), ("Shall I go on?", "tell me once it is all done"))

    def test_one_part_that_differs_makes_it_another_one(self):
        self.see("a", "Notify the user at the end of a job")
        for part in align.PARTS:
            one, = self.align([self.seen(same_as=self.row("Notify the user at the end of a job")["id"])],
                              lambda case, part=part: self.answer(same_as=self.known(case, "Notify"), same={**dict.fromkeys(align.PARTS, True), part: False}))
            self.assertEqual(one["same_as"], "", part)

    def test_what_the_message_does_not_show_and_a_one_off_are_dropped(self):
        for more in ({"shows": False}, {"lasting": False}, {"shows": "yes"}):
            self.assertEqual(self.align([None, self.seen()], lambda case, more=more: self.answer(**more)), [None, None])

    def test_the_type_is_corrected_and_a_condition_is_kept(self):
        one, = self.align([self.seen("Run the tests", when="Before a commit")], lambda case: self.answer(type="action"))
        self.assertEqual((one["kind"], one["text"]), ("action", "Run the tests. When: Before a commit"))
        word, odd = self.align([self.seen("put aside", "word", "shelved"), self.seen()], lambda case: self.answer(type="action" if case["id"] == 0 else "nonsense"))
        self.assertEqual((word["kind"], odd["kind"]), ("word", "want"))

    def test_a_word_is_compared_only_with_its_own_meanings(self):
        self.word("a", "put aside for later")
        self.see("a", "Put things aside for later")
        self.align([self.seen("put aside", "word", "shelved")], lambda case: self.answer())
        self.assertEqual([row["text"] for row in self.sent[0]["known"]], ["shelved: put aside for later"])

    def test_an_answer_that_is_missing_is_a_bad_reply(self):
        with self.assertRaises(align.BadReply):
            align.aligned([self.seen()], self.piece, None, lambda prompt: {"cases": []})

    def test_many_are_asked_in_parts(self):
        found = self.align([self.seen(f"Wish number {n}") for n in range(30)], lambda case: self.answer())
        self.assertEqual((len(self.sent), len(found), None in found), (30, 30, False))

    def test_what_was_saved_meanwhile_is_compared_again(self):
        self.see("a", "Finish the work early")
        newest = store.memories()[-1]["number"]
        found = [self.seen(), self.seen("Likes tabs", same_as="known")]
        self.assertEqual(self.align(found, lambda case: self.answer(), align.compared_again, after=newest), found)
        self.assertEqual(self.sent, [])
        self.see("b", "Say it when work is over")
        one, other = self.align(found, lambda case: self.answer(same_as=self.known(case, "over"), shows=False), align.compared_again, after=newest)
        self.assertEqual((one["same_as"], other["same_as"]), (self.row("Say it when work is over")["id"], "known"))
        self.assertEqual([row["text"] for row in self.sent[0]["known"]], ["Say it when work is over."])

    def test_the_part_around_the_quote_is_shown(self):
        message = "x " * 3000 + "Tell me, once it is all done " + "y " * 3000
        self.assertIn("once it is all done", align.around_quote(message, "tell me once it is all done"))
        self.assertTrue(align.around_quote(message, None).startswith("x x"))
        self.assertLessEqual(len(align.around_quote(message, "all done")), align.LETTERS_OF_MESSAGE)


if __name__ == "__main__":
    unittest.main()
