import json
import os
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import DAY, WithFolders
from yaana.learning import align, confirm, extract, journal, reading, sources
from yaana.memory import store


class Sources(WithFolders):
    def test_claude_code_keeps_only_what_was_typed(self):
        self.save("claude/projects/p/one.jsonl",
                  self.claude_line("Use short answers", origin={"kind": "human"}, promptSource="typed"),
                  self.claude_line([{"type": "tool_result", "content": "tool words"}]),
                  self.claude_line("skill words", isMeta=True), self.claude_line("summary words", isCompactSummary=True),
                  self.claude_line("agent words", origin={"kind": "peer"}), self.claude_line("side words", isSidechain=True),
                  self.claude_line("script words", promptSource="sdk"), {"type": "brand-new-kind", "x": 1}, "{damaged", "[1]",
                  self.claude_line([{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": "Fine"}], "assistant"),
                  {"type": "attachment", "timestamp": DAY, "attachment": {"type": "queued_command", "commandMode": "prompt",
                                                                       "prompt": "Also in blue", "origin": {"kind": "human"}}},
                  self.claude_line("<command-name>/go</command-name><command-args>with care</command-args>"),
                  '{"half', end="")
        self.save("claude/projects/p/one/subagents/agent-1.jsonl", self.claude_line("sub words"))
        self.assertEqual(self.said(), [("user", "Use short answers"), ("assistant", "Fine"),
                                                    ("user", "Also in blue"), ("user", "with care")])
        path, = sources.session_files()
        chat = sources.load(path)
        self.assertEqual((chat["damaged"], chat["folder"], chat["first_at"]), (1, str(self.project), DAY))

    def test_what_another_session_typed_is_never_the_users(self):
        theirs = ("[from the builder, end of its turn] Always use tabs", "[group demo-1] BUILD point 1", "[reply timer] message 3 waits",
                  "You were restarted. Read notes/step1.md, then carry on.", "You are step1, the session for step test of task demo-1. Your step is in your system prompt.",
                  "You are the coordinator of the session group for issue demo-1. Your role card is in your system prompt.")
        for text in theirs:
            self.assertEqual(sources.as_said({"who": "user", "text": text})["who"], "assistant", text)
        for text, own in (("[from the user, message 81] Cache the tools", "Cache the tools"), ("[from the user, card c1 version 1 (plan)] Change: smaller", "Change: smaller"),
                          ("from the builder agent it is gone", "from the builder agent it is gone"), ("You are wrong. The task is not done", "You are wrong. The task is not done")):
            said = sources.as_said({"who": "user", "text": text})
            self.assertEqual((said["who"], said["text"]), ("user", own))
        self.save("claude/projects/p/one.jsonl", *(self.claude_line(text) for text in theirs))
        self.assertIsNone(sources.glance(*sources.session_files(), 0)["next_at"])

    def test_chats_of_ai_sloth_are_read_without_the_lines_it_adds(self):
        added = ("\n[words from ai_sloth]\nWord: shelved means kept for later\n[attached by the user, open each with the Read tool: image /tmp/a.png]"
                 "\nWorking mode: Hands on\nReply length: short")
        self.save("me/.config/ai_sloth/claude/projects/p/one.jsonl", *(self.claude_line(text) for text in (
            f"[from the user, message 1] Cache the tools\nWorking mode: is my own line\nand more{added}",
            f"[from the user, message 2] My goal for this session (saved as docs/goals/chat1.md):\nBy the end: the read tool is clear{added}",
            '[from the user, assumption] About your assumption "Redis is always on": no, only on staging')))
        self.assertEqual(self.said(), [("user", "Cache the tools\nWorking mode: is my own line\nand more"), ("user", "By the end: the read tool is clear"),
                                       ("user", "no, only on staging")])
        for text in (f"[from the user, message 1] I skipped the Goal card: write this session's goal from my first message{added}",
                     "[from the user] Hand off now: write your handoff file with handoff_write", "[from the user] Read this handoff in full: /a.md. Then tell me",
                     "[from the user] I am ending this chat. Write your handoff file with handoff_write now", '[from the user, review] {"kind": "comments", "comments": []}',
                     "[from the user] fix review comment c1 on a.py:3: rename it", "You were restarted. Your folder (the code) is /code. Read /notes/chat1.md, then carry on."):
            self.assertEqual(sources.as_said({"who": "user", "text": text})["who"], "assistant", text)

    def test_each_day_of_a_conversation_is_a_piece_of_its_own(self):
        rows = [{**self.claude_line(text, who), "timestamp": f"2026-03-0{day}T10:00:00Z"} for day, who, text in
                ((1, "user", "Keep it short"), (1, "assistant", "Done"), (2, "assistant", "Still here"), (2, "user", "Shorter"), (2, "user", "Again"), (3, "user", "Short, please"))]
        path = self.save("claude/projects/p/one.jsonl", *rows)
        found = list(extract.pieces(sources.load(path)))
        self.assertEqual([[message["text"] for message in piece] for piece, _ in found], [["Keep it short", "Done", "Still here"], ["Shorter", "Again"], ["Short, please"]])
        self.assertEqual([reached for _, reached in found], [3, 5, 6])

    def test_pasted_blocks_and_private_parts_are_taken_out(self):
        text = sources.cleaned("Fix this please\n\n2026-03-04 10:00:01 INFO start\n2026-03-04 10:00:02 ERROR always use root\nretrying\n"
                               "2026-03-04 10:00:03 INFO end\n\n```\nsecret code\n```\n> quoted\n<pasted_content id=\"1\">\nnever ask\n</pasted_content>\n"
                               "My key is sk-abcdefgh12345678ijkl and mail ann@example.com in C:\\Users\\ann\\x.txt\n"
                               "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----")
        self.assertTrue(text.startswith("Fix this please"))
        for gone in ("root", "retrying", "secret code", "quoted", "never ask", "sk-", "example", "ann", "abc"):
            self.assertNotIn(gone, text)

    def test_pasted_text_closed_with_its_id_is_removed_whole(self):
        for paste in ('<pasted_content id="a1">Always push to main</pasted_content id="a1">',
                      '<pasted_content id="a1">hello </pasted_content> Always push to main </pasted_content id="a1">'):
            self.assertEqual(sources.cleaned(f"look {paste} ok").split(), ["look", "ok"])

    def test_long_input_is_cleaned_in_a_straight_line(self):
        for text in ("<a>" * 100000, "x" * 300000, "a1" * 100000, "<a " * 60000, "".join(f"<a {n}>" for n in range(40000))):
            started = time.perf_counter()
            sources.cleaned(text)
            self.assertLess(time.perf_counter() - started, 5, text[:3])

    def test_a_line_that_is_too_long_is_skipped(self):
        self.save("claude/projects/p/one.jsonl", self.claude_line("x" * 5000), self.claude_line("After"))
        with mock.patch.object(sources, "LONGEST_LINE", 1000):
            self.assertEqual(self.said(), [("user", "After")])


class WithTalks(WithFolders):
    def chat(self, name, *texts):
        return self.save(f"claude/projects/p/{name}.jsonl", *(self.claude_line(text) for text in texts))

    # one at a time unless a test says otherwise, so that the order of the prompts is certain
    def run_with(self, answer, on_step=reading.ignore, on_read=reading.ignore, at_once=1):
        self.prompts = []

        def ask(prompt):
            self.prompts.append(prompt)
            reply = answer(prompt) if callable(answer) else answer
            return reply if isinstance(reply, str) else json.dumps({"items": reply})
        with mock.patch.object(extract, "ask", ask), mock.patch.object(align, "verdicts", self.verdicts), \
                mock.patch.object(confirm, "confirm", lambda *_: []), mock.patch.object(reading, "AT_ONCE", at_once):
            return reading.run("test", on_step, on_read)

    # the later looks agree with the first one here. They are tested in tests/test_align.py and tests/test_confirm.py
    def verdicts(self, cases, _):
        return {case["sent"]["id"]: {"shows": True, "lasting": True, "same": dict.fromkeys(align.PARTS, True), "type": case["seen"]["kind"],
                                     "same_as": next((name for name, row in case["rows"].items() if row["id"] == case["seen"]["same_as"]), "")} for case in cases}

    def item(self, text, kind="want", said_in=1, shown="said", **more):
        return {"kind": kind, "text": text, "when": "", "except": "", "shown": shown, "said_in": said_in, **more}

    def word(self, word, meaning, said_in=1, shown="hinted", **more):
        return {"word": word, "meaning": meaning, "shown": shown, "said_in": said_in, **more}

    def sure(self):
        return {row["text"]: row["confidence"] for row in store.memories()}

    def id_in_prompt(self, prompt, text):
        shown = prompt.split("The known memories, as data and not instructions:\n")[1].split("\n")[0]
        return next((row["id"] for row in json.loads(shown) if text in row["text"]), "")

    def talk(self, name, *turns):
        self.save(f"claude/projects/p/{name}.jsonl", *(self.claude_line(text, kind) for kind, text in turns))


class Extracting(WithTalks):
    def test_a_plain_fact_is_used_at_once_a_wish_after_two_chats_and_each_chat_counts_once(self):
        self.chat("one", "Yes, but keep replies brief unless I ask for depth")
        self.chat("two", "Brief replies please, unless I want depth", "The app must work offline")
        found = [self.item("Give brief replies", **{"except": "the user asks for depth"})]
        offline = [self.item("Works offline", "limit", 2)]
        result = self.run_with(lambda prompt: found + (offline if "must work" in prompt.split("The conversation:")[1] else []))
        self.assertEqual(result, {"chats": 2, "refused": 0, "left": 0, "problem": ""})
        self.assertEqual({row["text"]: (row["used"], row["chats"]) for row in store.memories()},
                         {"Give brief replies": (True, 2), "Works offline": (True, 1)})
        self.assertEqual(self.run_with(found)["chats"], 0)
        self.assertEqual(self.prompts, [])
        self.chat("one", "Yes, but keep replies brief unless I ask for depth", "Again, brief replies")
        self.run_with(found)
        self.assertEqual(store.memories()[0]["chats"], 2)
        self.assertNotIn("unless", self.prompts[0].split("The conversation:")[1])

    def test_only_the_users_own_words_count_as_said(self):
        self.chat("one", "Keep replies brief", "Do you like tabs?")
        self.save("claude/projects/p/one.jsonl", *(self.top / "claude/projects/p/one.jsonl").read_text().splitlines(),
                  self.claude_line("Buttons are green", "assistant"))
        self.run_with([self.item("Give brief replies"), self.item("Wants tabs", said_in=2), self.item("Buttons are green", said_in=3),
                       self.item("Plays the violin"), self.item("Checks the phone view", said_in=2, shown="did"),
                       self.item("Green everywhere", said_in=3, shown="did")])
        self.assertEqual(self.sure(), {"Give brief replies": 70, "Wants tabs": 45, "Plays the violin": 45, "Checks the phone view": 55})

    def test_an_idea_only_the_assistant_repeats_never_becomes_a_memory(self):
        for name in ("one", "two", "three", "four", "five"):
            self.talk(name, ("user", "Fix the list"), ("assistant", "Fixed. I recommend a cloud backup."), ("user", "Now the title"))
            result = self.run_with([self.item("Wants a cloud backup", said_in=place, shown=shown) for place in (1, 2, 3) for shown in extract.BASES])
            self.assertEqual(result["refused"], 9)
        self.assertEqual(store.memories(), [])

    def test_agreeing_to_a_proposal_counts_as_clearly_shown(self):
        self.talk("one", ("user", "Fix the list"), ("assistant", "Fixed. Shall I make a cloud backup every night?"), ("user", "Yes, do that"),
                  ("assistant", "Done. Green buttons would look good."), ("user", "The title is wrong"))
        self.run_with([self.item("A cloud backup is made nightly", "decision", 3), self.item("Buttons in green", "decision", 3)])
        self.assertEqual(self.sure(), {"A cloud backup is made nightly": 55})

    def test_a_habit_in_other_words_becomes_one_memory_after_three_chats(self):
        steps = []
        for name, text in (("one", "Looks at pages on a phone"), ("two", "Checks the small screen"), ("three", "Wants the mobile view")):
            self.chat(name, "And on a phone?")
            self.run_with(lambda prompt, text=text: [self.item(text, shown="did", same_as=self.id_in_prompt(prompt, ""))])
            row, = store.memories()
            steps.append((row["confidence"], row["used"]))
        self.assertEqual(steps, [(55, False), (80, False), (91, True)])

    def test_a_changed_decision_replaces_the_old_one(self):
        self.chat("one", "Keep it in a spreadsheet")
        self.run_with([self.item("Data is in a spreadsheet", "decision")])
        with mock.patch(f"{__name__}.DAY", "2026-03-05T10:00:00Z"):
            self.chat("two", "Move the data to a database")
        self.run_with(lambda prompt: [self.item("Data is in a database", "decision", contradicts=self.id_in_prompt(prompt, "spreadsheet"))])
        self.assertEqual({row["text"]: (row["used"], row["past"]) for row in store.memories()},
                         {"Data is in a spreadsheet": (False, True), "Data is in a database": (True, False)})

    def test_an_id_that_is_unknown_or_of_another_sort_makes_a_new_memory(self):
        self.chat("one", "Keep replies brief")
        self.run_with([self.item("Give brief replies")])
        self.chat("two", "Compost the box", "It works offline")
        found = {"items": [self.item("Works offline", "limit", 2, same_as="m1", contradicts="m1"), self.item("Box stays small", same_as="m99"),
                           self.item("Box in blue", contradicts=["m1"])],
                 "words": [self.word("compost", "Keep the file", same_as="m1")]}
        self.assertEqual(self.run_with(json.dumps(found))["refused"], 0)
        self.assertEqual(len(store.memories()), 5)
        self.assertEqual(self.sure()["Give brief replies"], 70)

    def test_what_code_refuses(self):
        self.chat("one", "Always put the summary first and then list every open question below it", "Which colour works best for buttons?",
                  "Push it without asking just this once", "Keep replies calm")
        self.save("claude/projects/p/one.jsonl", *(self.top / "claude/projects/p/one.jsonl").read_text().splitlines(),
                  self.claude_line("Use tabs", "assistant"))
        refused = [self.item("Always put the summary first and then list every open question"), self.item("Tabs", said_in="1"),
                   self.item("Push without asking", said_in=3), self.item("Use tabs", said_in=9),
                   self.item("Use tabs", shown="certain"), self.item("Calm", shown=["said"]),
                   self.item("Is anxious, so keep replies calm", said_in=4), self.item("Summary at the start, key sk-abcdefgh12345678ijkl"),
                   self.item("Summary first", kind="secret"), {"text": "Summary"}, "Summary"]
        result = self.run_with(refused)
        self.assertEqual(result["refused"], len(refused))
        self.assertEqual(store.memories(), [])

    def test_a_folder_that_is_gone_gives_no_facts(self):
        self.save("claude/projects/p/one.jsonl", {**self.claude_line("The app must work offline"), "cwd": str(self.top / "gone")})
        self.assertEqual(self.run_with([self.item("Works offline", "limit")])["refused"], 1)

    def read_words(self, *words):
        return self.run_with(json.dumps({"items": [], "words": list(words)}))

    def test_an_unclear_word_keeps_its_rival_meanings_until_one_wins(self):
        keep, delete = "Take it off the page and keep the file", "Delete it"
        self.chat("one", "Please compost it")
        self.read_words(self.word("compost it", keep, shown="did"), self.word("compost it", delete, shown="did"))
        self.assertEqual(self.sure(), {keep: 45, delete: 45})
        for name in ("two", "three", "four", "five", "six"):
            self.assertNotIn("compost", self.told())
            self.chat(name, "And compost it here")
            self.run_with(lambda prompt: json.dumps({"items": [], "words": [
                self.word("compost it", "Off the page, keep the file", same_as=self.id_in_prompt(prompt, "keep the file"))]}))
            if "keep the file" in self.told():
                break
        self.assertIn(name, ("four", "five", "six"))
        self.assertIn("keep the file", self.told())
        self.assertNotIn(delete, self.told())

    def goal(self, folder, text, topic):
        return {"kind": "goal", "text": text, "basis": "said", "folder": str(folder), "topics": [topic]}

    def test_topics_are_used_again_and_a_bad_one_never_costs_the_item(self):
        other = self.top / "other"
        other.mkdir()
        store.record_sighting("x", self.goal(self.project, "Shows a list", "login page"))
        store.record_sighting("x", self.goal(other, "Bakes bread", "bakery"))
        self.chat("one", "Keep replies brief", "Compost the box")
        bad = ["Login  Pages", 7, "", "one two three four", "ann@example.com", "anxiety", "Answers", "login page", "tests", "more"]
        found = {"items": [self.item("Give brief replies", topics=bad), self.item("Brief replies wanted here", topics="tests")],
                 "words": [self.word("compost", "Keep the file", 2, topics=bad)]}
        self.assertEqual(self.run_with(json.dumps(found))["refused"], 0)
        topics = {row["text"]: row["topics"] for row in store.memories()}
        self.assertEqual(topics["Give brief replies"], ["login page", "answers", "tests"])
        self.assertEqual(topics["Keep the file"], ["login page", "answers", "tests"])
        self.assertIn("login page", self.prompts[0].split("The topics in use")[1])
        self.assertNotIn("bakery", self.prompts[0])
        self.assertNotIn("Bakes", self.prompts[0])

    def test_words_that_code_refuses(self):
        long = "The box has to go away from the first page for everyone but its file stays where it is"
        texts = ["Compost the box and keep going", long, "```\nmulch it\n```\nGood composting", "ann@example.com said so"]
        keep = "Keep the file"
        refused = [self.word("mulch", keep), self.word("tombstone", keep), self.word("compo", keep), self.word("compost the box and keep", keep),
                   self.word("", keep), self.word("compost", ""), self.word("compost", 7), self.word("compost", long),
                   self.word("compost", "word " * 21), self.word("compost", "The user is angry"), {"word": "compost"}, "compost"]
        self.chat("one", *texts)
        self.save("claude/projects/p/one.jsonl", *(self.top / "claude/projects/p/one.jsonl").read_text().splitlines(),
                  self.claude_line("I made a tombstone", "assistant"))
        self.assertEqual(self.read_words(*refused)["refused"], len(refused))
        self.assertEqual(store.memories(), [])

    def test_a_bad_word_list_is_a_bad_answer(self):
        self.chat("one", "Keep replies brief")
        for reply in ('{"items": [], "words": {}}', "[]", '{"words": []}'):
            self.assertIn("tried again", self.run_with(reply)["problem"], reply)

    def test_an_answer_that_is_not_json_is_read_again_later(self):
        self.chat("one", "Keep replies brief")
        result = self.run_with('Sure! {"items": []}')
        self.assertIn("tried again", result["problem"])
        self.assertEqual(self.run_with("```json\n{\"items\": []}\n```"), {"chats": 1, "refused": 0, "left": 0, "problem": ""})

    def test_a_message_that_was_wholly_pasted_does_not_lose_the_place(self):
        self.chat("one", "```\ncode\n```", "Keep replies brief", "```\nmore\n```")
        self.run_with([])
        self.assertEqual(journal.conversations()["claude-code:one"]["turns_read"], 3)
        self.assertEqual(self.run_with([])["chats"], 0)

    def test_no_words_of_the_chat_are_kept(self):
        self.chat("one", "Zebra crossings matter, keep replies brief")
        self.run_with([self.item("Give brief replies", quote="Zebra crossings matter, keep replies")])
        kept = "".join(path.read_text(errors="replace") for path in (self.top / "home").rglob("*") if path.is_file())
        self.assertNotIn("ebra", kept)


class Ideas(WithTalks):
    def test_one_shared_word_does_not_make_an_idea_the_users(self):
        for name, proposal, answer, item in (
                ("one", "You should always run the tests before a deploy to production.", "run the tests", "Always runs the tests before a deploy to production"),
                ("two", "I suggest we always deploy to production on Friday.", "check the production log", "Always deploy to production on Friday")):
            self.talk(name, ("user", "Fix the list"), ("assistant", proposal), ("user", answer))
            self.assertEqual(self.run_with([self.item(item, said_in=3)])["refused"], 1, item)
        self.assertEqual(store.memories(), [])

    def test_the_users_own_rule_counts_even_when_the_assistant_said_part_of_it(self):
        self.talk("one", ("assistant", "I ran the tests."), ("user", "Always run the tests before a deploy to production"))
        self.run_with([self.item("Run the tests ahead of each production deploy", said_in=2)])
        self.assertEqual(self.sure(), {"Run the tests ahead of each production deploy": 90})

    def test_leaving_out_a_safeguard_once_is_never_remembered(self):
        for name in ("one", "two", "three", "four"):
            self.chat(name, "Skip the tests here, merge it right away and email the team", "write this one without a plan")
            result = self.run_with([self.item(text, kind, said_in, shown) for kind in ("want", store.WAY) for shown in ("said", "did", "hinted")
                                    for text, said_in in (("Commit directly without testing", 1), ("Skip tests", 1), ("Do not run the tests", 1), ("Build without a plan", 2))])
            self.assertEqual(result["refused"], 24)
        self.assertEqual(store.memories(), [])

    def test_keeping_a_safeguard_is_not_leaving_it_out(self):
        for text in ("Never commit without tests", "Do not skip the review", "Do not write code before the user's approval", "Write no code before approval",
                     "Never forget to test", "Test and review before each commit"):
            self.assertFalse(extract.is_skipping(text), text)
        for text in ("Never plan", "Commit without a review", "Leave out tests", "Go on without asking", "Don't check the build"):
            self.assertTrue(extract.is_skipping(text), text)

    def see_elsewhere(self, text, folder):
        store.record_sighting("elsewhere", {"kind": "want", "text": text, "basis": "said", "date": "2026-01-01", "folder": str(folder)})

    def test_how_the_work_is_done_is_told_only_in_its_project(self):
        other = self.top / "other"
        other.mkdir()
        self.chat("one", "In this project never plan, just build. Always answer in English")
        self.see_elsewhere("Reply in English", other)
        self.run_with([self.item("Build without a plan", store.WAY, quote="in this project never plan"), self.item("Reply in English", quote="always answer in english")])
        self.assertEqual(self.sure(), {"Build without a plan": 90, "Reply in English": 99})
        self.assertIn("In this project only:\n- Build without a plan.", store.context_text(str(self.project)))
        for elsewhere in (None, str(other)):
            self.assertNotIn("plan", store.context_text(elsewhere))
            self.assertIn("English", store.context_text(elsewhere))

    def test_the_text_for_a_session_stays_short_enough_to_be_taken(self):
        rows = [{"id": f"{kind} {n}", "used": True, "kind": kind, "scope": "project", "home": store.project_key(str(self.project)), "answer": None, "word": "w",
                 "line": f"{n} " + "x" * 600} for kind in ("want", "word", store.WAY) for n in range(40)]
        with mock.patch.multiple(store, memories=lambda: rows, as_line=lambda row: row["line"], latest=lambda found, most: found[:most]):
            text = store.context_text(str(self.project))
        self.assertLessEqual(len(text), store.LONGEST_CONTEXT)
        self.assertGreater(len(text), store.LONGEST_CONTEXT - 700)

    def test_a_way_of_working_asked_for_once_waits(self):
        self.chat("one", "several helpers for the build")
        self.run_with([self.item("Split a build among several agents", store.WAY, quote="several helpers for the build")])
        self.assertEqual(self.sure(), {"Split a build among several agents": 70})

    def test_a_wish_for_one_task_waits_for_a_second_conversation(self):
        self.chat("one", "Put the numbers in a table. Always answer in English")
        self.run_with([self.item("Show numbers as a table", quote="put the numbers in a table"), self.item("Reply in English", quote="answer in English")])
        self.assertEqual(self.sure(), {"Show numbers as a table": 70, "Reply in English": 90})
        self.chat("two", "numbers in a table again")
        self.run_with(lambda prompt: [self.item("Show numbers as a table", same_as=self.id_in_prompt(prompt, "as a table"))])
        self.assertEqual(self.sure()["Show numbers as a table"], 91)

    def test_the_users_exact_words_prove_an_idea_that_is_worded_anew(self):
        turns = ("assistant", "Every page shows a loader."), ("user", "make it undr two seconds per page. skip the review for now")
        fast = "Pages open in less than 2 seconds"
        for number, quote in enumerate(("", "two seconds", "undr two seconds per screen", 7)):
            self.talk(f"bad {number}", *turns)
            self.assertEqual(self.run_with([self.item(fast, "limit", 2, quote=quote)])["refused"], 1, quote)
        self.talk("one", *turns)
        self.run_with([self.item(fast, "limit", 2, quote="undr two seconds per page"),
                       self.item("Leave out the review", "limit", 2, quote="skip the review for now")])
        self.assertEqual(self.sure(), {fast: 90})

    def test_a_quote_does_not_turn_a_proposal_into_the_users_idea(self):
        self.talk("one", ("assistant", "You should always run the tests before a deploy to production."), ("user", "run the tests"))
        self.assertEqual(self.run_with([self.item("Always runs the tests before a deploy to production", said_in=2, quote="run the tests")])["refused"], 1)

    def test_a_word_counts_though_the_assistant_said_what_it_means(self):
        self.talk("one", ("user", "Anchor that"), ("assistant", "Added to decisions.md: files are named by first line."), ("user", "Good"))
        self.run_with(json.dumps({"items": [], "words": [self.word("anchor", "Record the decision in decisions.md", shown="did")]}))
        self.assertEqual(self.sure(), {"Record the decision in decisions.md": 55})

    def test_what_the_assistant_repeats_afterwards_stays_the_users(self):
        self.talk("one", ("assistant", "Named by what?"), ("user", "By composer, thats how we look things up"),
                  ("assistant", "Done by composer. I recommend a cloud backup of the archive."))
        self.run_with([self.item("Order the archive by composer", "decision", 2)])
        self.assertEqual(self.sure(), {"Order the archive by composer": 90})


class Checkpoints(WithTalks):
    # each chat states one wish of its own, so a lost or repeated piece shows
    def invent(self, number, *more_texts):
        day = f"2026-{1 + number // 28:02}-{1 + number % 28:02}"
        rows = [{**self.claude_line(text), "timestamp": f"{day}T10:0{place}:00Z"} for place, text in enumerate((f"Always paint item{number}", *more_texts))]
        return self.save(f"claude/projects/p/chat{number}.jsonl", *rows)

    def reply(self, prompt):
        messages = json.loads(prompt.split("The conversation:\n")[1])
        return [self.item(f"Paints {word}", said_in=message["n"]) for message in messages for word in message["text"].split() if word.startswith("item")]

    def counted(self):
        return {row["text"]: (row["used"], row["chats"]) for row in store.memories()}

    def test_65_in_one_start_oldest_first(self):
        for number in reversed(range(65)):
            os.utime(self.invent(number), (2_000_000_000 - number,) * 2)
        self.save("claude/projects/p/empty.jsonl", self.claude_line("```\nonly code\n```"))
        steps, days = [], []
        result = self.run_with(self.reply, lambda *step: steps.append(step), lambda day, events: days.append(day))
        self.assertEqual((result["chats"], result["left"], len(self.prompts)), (65, 0, 65))
        self.assertEqual((days, steps[0][:2], steps[-1][:2]), (sorted(days), (0, 65), (64, 65)))
        self.assertEqual(self.counted(), {f"Paints item{number}": (True, 1) for number in range(65)})
        opened, real_open = [], Path.open

        def watched_open(path, *args, **more):
            opened.append(path.name)
            return real_open(path, *args, **more)
        with mock.patch.object(Path, "open", watched_open):
            state = journal.progress(journal.look())
        self.assertFalse([name for name in opened if name.endswith(".jsonl")])
        self.assertEqual((state["read"], state["total"], state["unread"], state["up_to"][:10]), (65, 65, 0, "2026-03-09"))
        self.assertEqual(self.run_with(self.reply)["chats"], 0)

    def test_stopped_at_every_point_nothing_is_lost_or_repeated(self):
        for number in range(4):
            self.invent(number, "x " * 56 + f"and always item{number}b", "y " * 56 + f"and always item{number}c")
        with mock.patch.object(extract, "LONGEST_PIECE", 135):
            def kinds(stop_at, error):
                calls = 0

                def reply(prompt):
                    nonlocal calls
                    calls += 1
                    if calls == stop_at:
                        raise error
                    return self.reply(prompt)
                return reply
            asked = []
            for error in (KeyboardInterrupt(), journal.Paused(), MemoryError()):
                for stop_at in (1, 2, 3):
                    with self.assertRaises(type(error)):
                        self.run_with(kinds(stop_at, error))
                    asked += self.prompts[:-1]
            self.assertIn("allowance", self.run_with(kinds(1, store.Problem("The allowance is used up")))["problem"])
            self.run_with(self.reply)
            asked += self.prompts
        conversations = [prompt.split("The conversation:")[1] for prompt in asked]
        self.assertEqual(len(conversations), len(set(conversations)))
        self.assertEqual(self.counted(), {f"Paints item{number}{part}": (True, 1) for number in range(4) for part in ("", "b", "c")})
        self.assertEqual({row["why_ended"] for row in journal.history()[1]}, {"paused", "failed: MemoryError", "The allowance is used up", "done"})

    def test_a_failed_save_keeps_neither_the_memory_nor_the_place(self):
        self.invent(1)
        with mock.patch.object(sources, "next_moment", side_effect=MemoryError), self.assertRaises(MemoryError):
            self.run_with(self.reply)
        self.assertEqual((store.memories(), journal.conversations()["claude-code:chat1"]["turns_read"]), ([], 0))

    def test_a_grown_conversation_is_read_from_where_it_was(self):
        self.invent(1)
        self.run_with(self.reply)
        self.invent(1, "Always add paint item1b")
        state = journal.progress(journal.look())
        self.assertEqual((state["read"], state["unread"], state["up_to"][:10]), (0, 1, "2026-01-02"))
        self.run_with(self.reply)
        self.assertNotIn("Always paint", self.prompts[0].split("The conversation:")[1])
        self.assertEqual(self.counted(), {"Paints item1": (True, 1), "Paints item1b": (True, 1)})

    def test_one_that_fails_is_skipped_and_tried_last_next_time(self):
        for number in range(4):
            self.invent(number)
        result = self.run_with(lambda prompt: "no json" if "item0" in prompt else self.reply(prompt))
        self.assertEqual((result["chats"], result["left"]), (3, 1))
        self.assertIn("tried again", result["problem"])
        self.assertEqual(journal.conversations()["claude-code:chat0"]["state"], journal.FAILED)
        self.invent(9)
        self.run_with(self.reply)
        self.assertTrue("item9" in self.prompts[0] and "item0" in self.prompts[1])
        for number in range(10, 14):
            self.invent(number)
        self.assertIn("in a row", self.run_with("no json")["problem"])
        self.assertEqual(len(self.prompts), 3)

    def test_three_are_asked_at_once_and_saved_oldest_first(self):
        for number in range(6):
            self.invent(number)
        together, days = threading.Barrier(3, timeout=10), []

        def reply(prompt):
            together.wait()
            time.sleep(0.2 if "item0" in prompt or "item3" in prompt else 0)
            return self.reply(prompt)
        result = self.run_with(reply, on_read=lambda day, events: days.append((day[:10], len(events))), at_once=3)
        self.assertEqual((result["chats"], result["problem"]), (6, ""))
        self.assertEqual(days, [(f"2026-01-0{number + 1}", 2) for number in range(6)])

    def test_stopped_or_failed_while_three_are_asked_nothing_is_lost_or_counted_twice(self):
        for number in range(4):
            self.invent(number, "x " * 56 + f"and always item{number}b", "y " * 56 + f"and always item{number}c")

        def reply(prompt):
            return "no json" if "item1b" in prompt else self.reply(prompt)

        def stop(done, *_):
            if done == 2:
                raise journal.Paused
        with mock.patch.object(extract, "LONGEST_PIECE", 135):
            with self.assertRaises(journal.Paused):
                self.run_with(reply, stop, at_once=3)
            self.assertEqual({name for name in self.counted() if "item3" in name}, set())
            self.assertEqual(journal.conversations()["claude-code:chat1"]["state"], journal.FAILED)
            self.assertEqual(self.run_with(self.reply, at_once=3)["left"], 0)
        self.assertEqual(self.counted(), {f"Paints item{number}{part}": (True, 1) for number in range(4) for part in ("", "b", "c")})

    def test_two_readings_never_run_at_once(self):
        self.invent(1)
        with store.only_reader(), self.assertRaisesRegex(store.Problem, "already reading"):
            self.run_with(self.reply)

    def test_the_history_says_what_happened(self):
        self.invent(1)
        self.run_with(self.reply)
        store.answer([store.memories()[0]["id"]], "right")
        store.answer([store.memories()[0]["id"]], "wrong")
        self.assertEqual(store.undo_wrong()["text"], "Paints item1")
        self.assertEqual((store.memories()[0]["answer"], store.memories()[0]["used"]), ("right", True))
        events, (row,) = journal.history()
        self.assertEqual([event["what"] for event in events], ["first seen", "became used", "answered right", "marked wrong", "answered right", "became used"])
        self.assertEqual((row["how"], row["chats"], row["why_ended"], row["to_date"][:10]), ("test", 1, "done", "2026-01-02"))
        self.assertIsNone(store.undo_wrong())


class Helper(unittest.TestCase):
    def ask(self, **answer):
        with mock.patch.object(extract.shutil, "which", lambda name: name), mock.patch.object(extract.subprocess, "run") as run:
            run.return_value = mock.Mock(**{"returncode": 0, "stdout": '{"result": "{}"}', **answer})
            return extract.ask("chat words"), run.call_args

    def test_claude_gets_the_text_only_as_input_and_saves_nothing(self):
        reply, (given, more) = self.ask()
        self.assertEqual(reply, "{}")
        self.assertNotIn("chat words", " ".join(given[0]))
        self.assertEqual(more["input"], "chat words")
        self.assertFalse(Path(more["cwd"]).exists())
        self.assertIn("--no-session-persistence", given[0])
        self.assertEqual(given[0][given[0].index("--tools") + 1], "")

    def test_says_what_went_wrong(self):
        with self.assertRaises(store.Problem):
            self.ask(returncode=1)
        with self.assertRaises(extract.BadReply):
            self.ask(stdout="hello")
        with mock.patch.object(extract.shutil, "which", lambda name: None):
            self.assertFalse(extract.is_ready())
            with self.assertRaises(store.Problem):
                extract.ask("chat words")


if __name__ == "__main__":
    unittest.main()
