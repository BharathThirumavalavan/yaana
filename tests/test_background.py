import io
import json
import os
from contextlib import redirect_stdout
from unittest import mock

from tests.helpers import WithFolders
from yaana import cli, files
from yaana.learning import background, journal
from yaana.memory import store

OTHERS = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "beep"}]}],
                                      "SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "hello"}]}]}}


class Background(WithFolders):
    def setUp(self):
        super().setUp()
        started = mock.patch("yaana.learning.background.subprocess.Popen")
        self.started = started.start()
        self.addCleanup(started.stop)

    def yaana(self, *args):
        with redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="utf-8")) as out:
            code = cli.main(list(args))
            out.flush()
        return code, out.buffer.getvalue().decode()

    def settings(self):
        return json.loads(background.settings_file().read_text(encoding="utf-8"))

    def test_it_is_off_until_a_clear_yes(self):
        self.assertIn("is off", self.yaana("background")[1])
        self.assertEqual(self.yaana("background", "on")[0], 1)
        self.assertFalse(background.settings_file().exists())
        self.started.assert_not_called()

    def test_on_and_off_leave_the_other_settings_alone(self):
        self.save("claude/settings.json", OTHERS)
        self.yaana("background", "on", "--yes")
        self.yaana("background", "on", "--yes")
        now = self.settings()
        self.assertEqual((now["model"], now["hooks"]["Stop"]), ("opus", OTHERS["hooks"]["Stop"]))
        self.assertEqual(len(now["hooks"]["SessionStart"]), 2)
        self.assertIn("is on", self.yaana("background")[1])
        self.yaana("background", "off")
        self.assertEqual(self.settings(), OTHERS)

    def test_taking_yaana_away_turns_it_off(self):
        self.yaana("background", "on", "--yes")
        with mock.patch("yaana.assistant.command_file.terminal_folder", return_value=self.top / "bin"):
            self.yaana("setup", "--undo")
        self.assertFalse(background.is_on())

    def test_settings_it_does_not_understand_are_left_alone(self):
        for text in ("{damaged", '{"hooks": {"SessionStart": "x"}}', "[]"):
            path = self.save("claude/settings.json", text)
            before = path.read_bytes()
            self.assertEqual(self.yaana("background", "on", "--yes")[0], 1)
            self.assertEqual(path.read_bytes(), before)

    def test_a_session_start_only_starts_a_reading_and_says_nothing(self):
        files.home().mkdir()
        self.assertEqual(self.yaana("read", "--by-itself"), (0, ""))
        self.assertEqual(self.started.call_args.args[0][-2:], ["read", "--quietly"])

    def test_the_reader_itself_starts_no_reading(self):
        with mock.patch.dict(os.environ, {background.INSIDE: "1"}):
            self.yaana("read", "--by-itself")
        self.started.assert_not_called()

    def test_it_reads_only_while_it_is_on(self):
        self.save("claude/projects/p/one.jsonl", self.claude_line("Use short answers"))
        with mock.patch("yaana.learning.extract.ask", return_value='{"items": [], "words": []}') as asked:
            self.yaana("read", "--quietly")
            asked.assert_not_called()
            self.yaana("background", "on", "--yes")
            self.yaana("read", "--quietly")
        asked.assert_called()
        with store.database() as db:
            self.assertEqual(db.execute("SELECT how FROM readings").fetchall()[0][0], "background")

    def test_turning_it_off_stops_a_reading_that_is_going_on(self):
        for name in ("one", "two"):
            self.save(f"claude/projects/p/{name}.jsonl", self.claude_line(f"Use short answers {name}"))
        self.yaana("background", "on", "--yes")

        def answer(_):
            background.turn_off()
            return '{"items": [], "words": []}'
        with mock.patch("yaana.learning.extract.ask", side_effect=answer) as asked, mock.patch("yaana.learning.reading.AT_ONCE", 1):
            self.yaana("read", "--quietly")
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(len(journal.to_read(journal.look())), 1)
