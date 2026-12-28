import json
import unittest

from tests.helpers import WithHome
from yaana.memory import store


class ToolServer(WithHome):
    def talk(self, *requests, options=()):
        lines = [json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}) for n, (method, params) in enumerate(requests)]
        done = self.yaana("mcp", *options, input="\n".join(lines) + "\n", cwd=self.project)
        self.assertEqual(done.stderr, "")
        return [json.loads(line).get("result") for line in done.stdout.splitlines()]

    def test_a_plain_client(self):
        self.see_for_days("Prefers short answers")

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
        self.assertIn("enough days", found["content"][0]["text"])
        self.assertEqual(self.row("Runs offline, but may check for updates")["days"], 0)
        self.assertNotIn("tabs", self.told())

    def test_without_instructions(self):
        self.assertNotIn("instructions", self.talk(("initialize", {}), options=("--no-instructions",))[0])

    def test_starts_with_a_damaged_file(self):
        store.home().mkdir()
        store.database_file().write_text("{", encoding="utf-8")
        self.assertIn("damaged", self.talk(("initialize", {}))[0]["instructions"])


if __name__ == "__main__":
    unittest.main()
