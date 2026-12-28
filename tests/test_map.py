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
    def look(self, *path, page=0, narrow=False):
        return memory_map.look(store.memories(), store.project_names(), list(path), page, narrow)

    def save(self, text, *topics, replaces=""):
        store.save_fact("session", str(self.project), "decision", text, replaces, list(topics))
        return self.facts()[-1]["id"]

    # the names of the memories, and never more than fit
    def walk(self, *path, narrow=False):
        found, page, seen = set(), 0, {"more": True}
        while seen["more"]:
            seen = self.look(*path, page=page, narrow=narrow)
            self.assertLessEqual(len(seen["items"]), 6 if narrow else 12)
            for item in seen["items"]:
                found |= self.walk(*item["path"], narrow=narrow) if item["kind"] == "source" else {item["id"]}
            page += 1
        return found

    def test_every_memory_can_be_reached(self):
        for number in range(60):
            self.save(f"Rule number {number}", *([f"topic {number % 14}"] if number % 5 else [f"alone {number}"]))
        self.see("a", "Prefers tea", "said")
        self.see("a", "Prefers coffee")
        self.word("a", "put aside")
        everything = {row["id"] for row in store.memories()}
        self.assertEqual(len(everything), 63)
        for narrow in (False, True):
            self.assertEqual(self.walk(narrow=narrow), everything)

    def test_what_is_used_comes_first_and_groups_the_biggest_first(self):
        self.see("a", "Prefers coffee", day=9)
        self.see("a", "Prefers tea", "said", day=2)
        self.see("a", "Prefers short answers", "said", day=3)
        self.assertEqual([item["label"] for item in self.look("you")["items"]], ["Prefers short answers", "Prefers tea", "Prefers coffee"])
        for number in range(13):
            self.save(f"Rule number {number}", "small" if number < 2 else "big" if number < 12 else "alone")
        project = "project:" + self.facts()[0]["project"]
        self.assertEqual([(item["label"], item["holds"]) for item in self.look()["items"]], [("About you", 3), ("project", 13)])
        self.assertEqual([(item["label"], item["holds"]) for item in self.look(project)["items"]], [("big", 10), ("small", 2), ("Other", 1)])

    def test_connections_are_what_is_stored(self):
        old = self.save("Exports are pictures", "exports")
        new = self.save("Exports are PDF files", "export", replaces=old)
        alone = self.save("The menu is shelved", "menus")
        self.word("a", "put aside")
        word, project = self.row("put aside")["id"], "project:" + self.facts()[0]["project"]

        def connected(name):
            return {item["id"]: item["detail"] for item in self.look(project, name)["items"]}
        self.assertEqual(connected(old), {new: "Newer, replaced this one", project: "Its project"})
        self.assertEqual(connected(new), {old: "Older, replaced by this one", project: "Its project"})
        self.assertEqual(connected(alone), {word: "Your word, used here", project: "Its project"})
        self.assertEqual(connected(word), {alone: "Uses this word", "words": "Where it belongs"})
        for number in range(12):
            self.save(f"Rule number {number}", "rules")
        self.assertEqual(connected(old)["topic:export"], "Its topic")
        paths = {item["id"]: item["path"] for item in self.look(project, "topic:export", old)["items"]}
        self.assertEqual(paths, {project: [project], "topic:export": [project, "topic:export"], new: [project, "topic:export", new]})

    def test_one_memory_leads_to_the_next_and_back_to_its_page(self):
        for number in range(20):
            self.save(f"Rule number {number}")
        project = "project:" + self.facts()[0]["project"]
        order = [item["id"] for page in (0, 1) for item in self.look(project, page=page)["items"]]
        seen = self.look(project, order[12])
        self.assertEqual(seen["beside"], {"place": 13, "of": 20, "before": [project, order[11]], "after": [project, order[13]]})
        self.assertEqual([step["page"] for step in seen["steps"][:2]], [0, 1])
        self.assertIsNone(self.look(project, order[0])["beside"]["before"])
        self.assertIsNone(self.look(project, order[19])["beside"]["after"])

    def test_search_finds_words_topics_and_projects(self):
        first = self.save("Ship in March", "planning")
        self.see("a", "Prefers TEA", "said")
        tea = self.row("Prefers TEA")["id"]
        for words, found in (("march ship", {first}), ("plan", {first}), ("project", {first}), ("tea", {tea}), ("tea march", set()), (" ", set())):
            with self.subTest(words):
                self.assertEqual({item["id"] for item in self.look("search:" + words)["items"]}, found)
        self.assertEqual(self.look("search:tea", tea)["steps"][1]["label"], "“tea”")

    def test_a_path_that_is_gone_ends_where_it_still_exists(self):
        self.see("a", "Prefers tea", "said")
        name = self.row("Prefers tea")["id"]
        store.answer([name], "right")
        self.assertEqual(self.look("you", name, "more")["here"]["id"], name)
        self.assertEqual(self.look("you", "gone")["here"]["id"], "you")
        self.assertIsNone(self.look("project:gone", name)["here"])
        self.assertEqual((self.look("you", page=99)["page"], self.look("you", page=-1)["page"]), (0, 0))
        store.answer([name], "wrong")
        self.assertIsNone(self.look("you", name)["here"])

    def test_nothing_is_made_for_an_empty_yaana(self):
        self.assertEqual((self.look()["items"], self.look()["all"]), ([], 0))
        self.assertFalse(store.home().exists())

    def test_erasing_takes_an_older_map_away(self):
        self.save("Ship in March")
        (store.home() / "map.json").write_text("{}", encoding="utf-8")
        store.erase_everything()
        self.assertFalse((store.home() / "map.json").exists())


if __name__ == "__main__":
    unittest.main()
