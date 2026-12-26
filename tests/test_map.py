import unittest

from tests.helpers import HIDDEN, WithHome
from yaana.assistant import tools
from yaana.memory import memory_map, store


class Topics(WithHome):
    def test_topics_are_cleaned_and_checked(self):
        self.see("a", "Prefers short answers", topics=[f"An{HIDDEN}swers", "answers", "Tone of voice"])
        self.assertEqual(store.memories()[0]["topics"], ["answers", "tone of voice"])
        for topics in (["a", "b", "c", "d"], [""], ["one two three four"], ["ann@example.com"], [1], "answers"):
            with self.subTest(topics), self.assertRaises(ValueError):
                self.see("a", "Prefers long answers", topics=topics)
            with self.subTest(topics), self.assertRaises(ValueError):
                self.save_fact("goal", "Ship in March", "", topics)
        self.assertEqual(len(store.memories()), 1)

    def save_fact(self, *given):
        return store.save_fact("session", str(self.project), *given)

    def test_a_repeat_brings_topics_and_the_most_used_come_first(self):
        self.see("a", "Prefers short answers")
        self.see("b", "Prefers short answers", topics=["answers"])
        self.see("a", "Wants tests", topics=["tests"])
        self.see("a", "Ship in March", kind="goal", topics=["tests"])
        self.assertEqual((store.memories()[0]["topics"], store.topics_in_use(str(self.project))), (["answers"], ["tests", "answers"]))

    def test_tools_take_topics(self):
        server = tools.ToolServer(str(self.project), True)
        for name, given in (("save_project_fact", {"kind": "goal", "text": "Ship in March"}), ("remember_word", {"word": "tidy", "meaning": "remove dead code"}),
                            ("remember_about_user", {"text": "Prefers short answers"})):
            self.assertFalse(server.tool_result(name, {**given, "topics": ["planning"]})["isError"])
        self.assertIn("(topics: planning)", store.search_facts(str(self.project), "ship"))
        self.assertEqual([row["topics"] for row in store.memories()], [["planning"]] * 3)

    def test_search_finds_topics_and_names_them(self):
        self.save_fact("decision", "No blood and no weapons", "", ["tone"])
        self.save_fact("goal", "Ship in March", "", ["planning"])
        found = store.search_facts(str(self.project), "tone")
        self.assertIn("No blood", found)
        self.assertNotIn("Ship in March", found)
        missed = store.search_facts(str(self.project), "violence")
        self.assertIn("None of the 2", missed)
        self.assertIn("tone, planning", missed)


class Map(WithHome):
    def draw(self, picked=None, narrow=False):
        return memory_map.draw(store.memories(), store.project_names(), picked, narrow)

    def save(self, text, *topics, replaces=""):
        store.save_fact("session", str(self.project), "decision", text, replaces, list(topics))
        return self.facts()[-1]["id"]

    def test_links_are_what_is_stored(self):
        old = self.save("Exports are pictures", "exports")
        new = self.save("Exports are PDF files", "export", replaces=old)
        alone = self.save("The menu is shelved", "menus")
        self.word("a", "put aside")
        word, project = self.row("put aside")["id"], "project:" + self.facts()[0]["project"]
        found = {row["id"]: row["detail"] for row in self.draw(old)["connections"]}
        self.assertEqual(found, {new: "Newer, replaced this one", "topic:export": "Shared topic", project: "Its project"})
        self.assertEqual({row["id"]: row["detail"] for row in self.draw(alone)["connections"]}, {word: "Your word, used here", project: "Its project"})
        self.assertEqual([row["id"] for row in self.draw(word)["connections"]], [alone])
        self.assertEqual({row["id"] for row in self.draw("topic:export")["connections"]}, {old, new})
        self.assertIsNone(self.draw("gone")["picked"])
        store.answer([word], "wrong")
        self.assertIsNone(self.draw(word)["picked"])

    def test_a_habit_and_a_fact_meet_at_their_topic(self):
        self.see("a", "Wants tests with every change", "said", topics=["testing"])
        fact = self.save("Every change ships with a test", "testing")
        self.assertEqual({row["id"] for row in self.draw("topic:test")["connections"]}, {fact, self.row("Wants tests with every change")["id"]})

    def test_it_stays_small_and_starts_with_what_is_used(self):
        for number in range(60):
            self.save(f"Rule number {number}", f"topic {number % 9}")
        self.see("a", "Prefers tea", "said", date=store.now())
        self.see("a", "Prefers coffee", "hinted", date=store.now())
        newest = self.row("Prefers tea")["id"]
        for narrow, most in ((False, 25), (True, 12)):
            for picked in (None, "project:" + self.facts()[0]["project"], self.facts()[0]["id"]):
                drawn = self.draw(picked, narrow)
                names = [node["id"] for node in drawn["nodes"]]
                self.assertLessEqual(len(names), most)
                self.assertEqual(len({(node["x"], node["y"]) for node in drawn["nodes"]}), len(names))
                self.assertTrue(all(one in names and other in names for one, other in drawn["links"]))
                self.assertIn(picked or newest, names)
                self.assertNotIn(self.row("Prefers coffee")["id"], names)

    def test_places_stay_put(self):
        for number in range(8):
            self.save(f"Rule number {number}", "rules")

        def places():
            return {node["id"]: (node["x"], node["y"]) for node in self.draw()["nodes"]}
        before = places()
        self.assertEqual(places(), before)
        self.save("A newcomer", "rules")
        self.assertEqual({name: place for name, place in places().items() if name in before}, before)
        (store.home() / "map.json").write_text("not json", encoding="utf-8")
        self.assertEqual(len(places()), len(before) + 1)
        store.erase_everything()
        self.assertFalse((store.home() / "map.json").exists())

    def test_nothing_is_made_for_an_empty_yaana(self):
        self.assertEqual(self.draw()["nodes"], [])
        self.assertFalse(store.home().exists())


if __name__ == "__main__":
    unittest.main()
