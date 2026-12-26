import json
import os
import subprocess
import sys
import time

from tests.helpers import WithHome, YAANA
from yaana.assistant import command_file
from yaana.memory import store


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
