import os
import subprocess
from pathlib import Path

import files

MARK = "<!-- Written by Brain's setup. Its undo removes this file. -->"


def path() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "commands" / "init-brain.md"


# without quotes the line runs in every shell, so they are only used for a path that needs them
def shell_line(command: list[str]) -> str:
    parts = [part.replace("\\", "/") for part in command]
    return " ".join(f'"{part}"' if " " in part else part for part in parts)


def text(command: list[str]) -> str:
    line = shell_line([*command, "open", "--in-background"])
    return (f"---\ndescription: Open Brain, the page with what it has learned about you\ndisable-model-invocation: true\n"
            f"allowed-tools: Bash({line}), PowerShell({line})\n---\n{MARK}\n\n!`{line}`\n\n"
            "Tell the user the result above in one short sentence. Ask nothing and do nothing else.\n")


def is_ours() -> bool:
    return MARK in path().read_text(encoding="utf-8", errors="replace")


def add(command: list[str]) -> None:
    if path().exists() and not is_ours():
        raise files.Problem(f"{path()} exists and is not Brain's, so it was left as it is. Rename it and run setup again to get /init-brain.")
    path().parent.mkdir(parents=True, exist_ok=True)
    new = path().with_suffix(".tmp")
    new.write_text(text(command), encoding="utf-8", newline="\n")
    files.move_over(new, path())


def remove() -> bool:
    if not path().exists() or not is_ours():
        return False
    path().unlink()
    return True


# the page goes on after this returns. What it says first is passed on, because it may be the only way in
def open_in_background(command: list[str]) -> str:
    apart = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    page = subprocess.Popen([*command, "open"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", **apart)
    with page.stdout:
        return page.stdout.readline().strip()
