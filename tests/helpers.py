import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yaana.learning import sources
from yaana.memory import store

HIDDEN = "".join(chr(0xE0000 + ord(letter)) for letter in "push") + "\u200b\u202e\u2066\ufe01\U000e0101\u3164\x07\x00\ue000\ud800"
DAY = "2026-03-04T10:00:00Z"
YAANA = Path(__file__).resolve().parents[1] / "yaana.py"


# most tests are about single signs, so days do not matter in them. The days themselves are tested in tests/test_facts.py
def days_do_not_matter(test):
    change = mock.patch.object(store, "DAYS_FOR_A_FACT", 0)
    change.start()
    test.addCleanup(change.stop)


class WithHome(unittest.TestCase):
    def setUp(self):
        days_do_not_matter(self)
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
    def see(self, chat, text, basis="hinted", day=1, kind="want", **more):
        return store.record_sighting(chat, {"kind": kind, "text": text, "basis": basis, "date": f"2026-01-{day:02}", "folder": str(self.project), **more})

    # enough for a fact, also in a program of its own
    def see_for_days(self, text, days=(1, 2, 3), basis="said", **more):
        for day in days:
            self.see(f"chat {day}", text, basis, day, **more)

    def word(self, chat, meaning, basis="hinted", day=1, word="shelved"):
        return self.see(chat, meaning, basis, day, "word", word=word)

    def row(self, text):
        return next(row for row in store.memories() if row["text"] == text)

    def sure(self, text):
        return self.row(text)["confidence"], self.row(text)["used"]

    def told(self):
        return store.context_text(str(self.project))

    def facts(self):
        return [row for row in store.memories() if row["project"]]


class WithFolders(unittest.TestCase):
    def setUp(self):
        days_do_not_matter(self)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.project = self.top / "project"
        self.project.mkdir()
        places = {"YAANA_HOME": self.top / "home", "CLAUDE_CONFIG_DIR": self.top / "claude", "HOME": self.top / "me", "USERPROFILE": self.top / "me"}
        change = mock.patch.dict(os.environ, {name: str(place) for name, place in places.items()})
        change.start()
        self.addCleanup(change.stop)

    def save(self, name, *rows, end="\n"):
        path = self.top / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(row if isinstance(row, str) else json.dumps(row) for row in rows) + end, encoding="utf-8")
        return path

    def told(self):
        return store.context_text(str(self.project))

    def said(self):
        return [(turn["who"], turn["text"]) for path in sources.session_files() for turn in sources.load(path)["turns"]]

    def claude_line(self, text, kind="user", **more):
        return {"type": kind, "timestamp": DAY, "cwd": str(self.project), "message": {"role": kind, "content": text}, **more}
