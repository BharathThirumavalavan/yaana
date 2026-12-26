import os
import subprocess
from pathlib import Path

from yaana import files
from yaana.assistant import command_file
from yaana.learning import journal

ENDING = " read --by-itself"
INSIDE = "YAANA_IS_READING"


# a linked settings file stays linked
def settings_file() -> Path:
    return (command_file.path().parent.parent / "settings.json").resolve()


def is_ours(hook: object) -> bool:
    command = hook.get("command") if isinstance(hook, dict) else None
    return isinstance(command, str) and command.endswith(ENDING) and "yaana.py" in command


def starts_in(settings: dict) -> list:
    hooks = settings.get("hooks") or {}
    starts = (hooks.get("SessionStart") or []) if isinstance(hooks, dict) else None
    if not isinstance(starts, list):
        raise files.Problem(f"Yaana does not understand the hooks in {settings_file()}, so it changed nothing.")
    return starts


def hooks_of(start: object) -> list:
    hooks = start.get("hooks") if isinstance(start, dict) else None
    return hooks if isinstance(hooks, list) else []


def is_on() -> bool:
    return any(is_ours(hook) for start in starts_in(files.read_file(settings_file()) or {}) for hook in hooks_of(start))


# everything else in the user's settings stays as it was
def without_ours(settings: dict) -> dict:
    kept = []
    for start in starts_in(settings):
        others = [hook for hook in hooks_of(start) if not is_ours(hook)]
        if others or len(others) == len(hooks_of(start)):
            kept.append({**start, "hooks": others} if len(others) != len(hooks_of(start)) else start)
    hooks = {key: value for key, value in (settings.get("hooks") or {}).items() if key != "SessionStart"}
    hooks |= {"SessionStart": kept} if kept else {}
    rest = {key: value for key, value in settings.items() if key != "hooks"}
    return {**rest, "hooks": hooks} if hooks else rest


def turn_on(command: list[str]) -> None:
    settings = without_ours(files.read_file(settings_file()) or {})
    ours = {"hooks": [{"type": "command", "command": command_file.shell_line(command) + ENDING, "timeout": 10}]}
    hooks = settings.get("hooks") or {}
    files.write(settings_file(), {**settings, "hooks": {**hooks, "SessionStart": [*hooks.get("SessionStart", []), ours]}})


def turn_off() -> bool:
    if not is_on():
        return False
    files.write(settings_file(), without_ours(files.read_file(settings_file())))
    return True


# Claude Code waits for this and shows the assistant what it prints, so it only starts the reading and says nothing
def start(command: list[str]) -> None:
    if os.environ.get(INSIDE):
        return
    apart = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    subprocess.Popen([*command, "read", "--quietly"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd=files.home(), **apart)


def stop_when_off(*_: object) -> None:
    if not is_on():
        raise journal.Paused


def read_quietly() -> None:
    from yaana.learning import reading
    if not is_on() or not journal.to_read(journal.look()):
        return
    try:
        reading.run("background", stop_when_off)
    except journal.Paused:
        return
