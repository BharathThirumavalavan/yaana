import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from yaana import files

MARK = "<!-- Written by Yaana's setup. Its undo removes this file. -->"


def path() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "commands" / "init-yaana.md"


# without quotes the line runs in every shell, so they are only used for a path that needs them
def shell_line(command: list[str]) -> str:
    parts = [part.replace("\\", "/") for part in command]
    return " ".join(f'"{part}"' if " " in part else part for part in parts)


def slash_command(line: str) -> str:
    return (f"---\ndescription: Open Yaana, the page with what it has learned about you\ndisable-model-invocation: true\n"
            f"allowed-tools: Bash({line}), PowerShell({line})\n---\n{MARK}\n\n!`{line}`\n\n"
            "Tell the user the result above in one short sentence. Ask nothing and do nothing else.\n")


def shell_script(line: str) -> str:
    return f"#!/bin/sh\n# Written by Yaana's setup. Its undo removes this file.\nexec {line} \"$@\"\n"


# leaving the batch file before the program starts keeps Windows from asking "Terminate batch job (Y/N)?" after Ctrl+C
def batch_file(line: str) -> str:
    return f"@rem Written by Yaana's setup. Its undo removes this file.\n@goto #_undefined_# 2>NUL || @{line} %*\n"


class Written:
    def __init__(self, place: Path, make: Callable[[str], str], line: str, find_line: str) -> None:
        self.place, self.make, self.line, self.find_line = place, make, line, find_line

    # ours is only what setup wrote itself, for whatever folder. One changed letter makes it the user's
    def is_ours(self) -> bool:
        text = self.place.read_text(encoding="utf-8", errors="replace")
        line = re.search(self.find_line, text, re.M)
        return bool(line) and self.make(line[1]) == text

    def check(self) -> None:
        if self.place.exists() and not self.is_ours():
            raise files.Problem(f"{self.place} exists and is not as Yaana's setup wrote it, so it was left as it is. Rename it and run setup again.")

    def add(self) -> None:
        self.check()
        files.write_text(self.place, self.make(self.line))
        self.place.chmod(0o755)

    def remove(self) -> bool:
        if not self.place.exists() or not self.is_ours():
            return False
        self.place.unlink()
        return True


def slash_file(command: list[str]) -> Written:
    return Written(path(), slash_command, shell_line([*command, "open", "--in-background"]), r"^!`(.+)`$")


def terminal_folder() -> Path:
    return Path.home() / ".local" / "bin"


def terminal_files(command: list[str]) -> list[Written]:
    line = shell_line(command)
    found = [Written(terminal_folder() / "yaana", shell_script, line, r'^exec (.+) "\$@"$')]
    return [*found, Written(terminal_folder() / "yaana.cmd", batch_file, line, r"\|\| @(.+) %\*$")] if os.name == "nt" else found


def is_on_path() -> bool:
    return any(part and Path(part) == terminal_folder() for part in os.environ.get("PATH", "").split(os.pathsep))


# the page goes on after this returns. What it says first is passed on, because it may be the only way in
def open_in_background(command: list[str]) -> str:
    apart = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    page = subprocess.Popen([*command, "open"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", **apart)
    with page.stdout:
        return page.stdout.readline().strip()
