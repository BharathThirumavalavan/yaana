import argparse
import json
import sqlite3
import sys
from pathlib import Path

from yaana import ME
from yaana.assistant import command_file
from yaana.files import read_file
from yaana.learning import background
from yaana.memory import store

HELP = """yaana                        how much it knows, how far it has read, and a menu
yaana read [--yes]           read new conversations, oldest first, from where it stopped
yaana background [on|off]    read new conversations by itself, whenever a Claude Code session starts
yaana list                   what it knows, with a number for each
yaana wrong <number>         remove one that is wrong
yaana undo                   take the last "wrong" back
yaana join <project> <into>  count two projects as one, such as two folders for the same work
yaana split <project>        take a join back
yaana history [--all]        what happened when
yaana open                   the page with the map
yaana status                 what is stored and where
yaana import <file>          add statements and words from a JSON file
yaana setup                  add the yaana command and /init-yaana, and let other programs find Yaana
yaana setup --command-only   only add /init-yaana
yaana setup --undo           take all of these away again; what Yaana learned stays
yaana context --folder <path>     print what an assistant is told about you, in every project and in that one, as JSON
yaana mcp [--folder <path>]       run the tool server that an assistant starts by itself"""


# another program reads this output, so it is JSON whatever goes wrong
def print_context(folder: str | None) -> None:
    try:
        answer = {"text": store.context_text(folder)}
    except (OSError, ValueError, sqlite3.Error) as error:
        answer = {"text": "", "problem": str(error)}
    print(json.dumps(answer))


def print_status() -> None:
    print(f"Everything is in {store.home()}, on this computer only.")
    rows = store.memories()
    for name, kinds in (("About you", store.ABOUT), ("Your words", ("word",)), ("Project facts", store.KINDS)):
        some = [row for row in rows if row["kind"] in kinds and row["answer"] != "wrong"]
        print(f"{name}: {sum(row['used'] for row in some)} in use, {sum(not row['used'] and not row['past'] for row in some)} still learning.")
    print("Your assistant sees only what is in use. Nothing here waits for you.")


def import_file(path: Path) -> bool:
    added, repeated, refused = store.import_file(path)
    print(f"{added} added, {repeated} already there, {len(refused)} refused.")
    for reason in refused:
        print(reason)
    return not refused


def is_our_app(app: Path) -> bool:
    command = (read_file(app) or {}).get("command")
    return isinstance(command, list) and command[-1:] == ME[-1:]


def undo_setup(is_command_only: bool) -> None:
    app = store.home() / "app.json"
    written = [command_file.slash_file(ME), *([] if is_command_only else command_file.terminal_files(ME))]
    if not is_command_only and background.turn_off():
        print("Background reading is off.")
    removed = [str(one.place) for one in written if one.remove()]
    if not is_command_only and is_our_app(app):
        app.unlink()
        removed.append(str(app))
    print("\n".join(["Removed:", *removed] if removed else ["There was nothing of Yaana's to remove."]))
    print(f"What Yaana learned is still in {store.home()}.")


def set_up(options: argparse.Namespace) -> None:
    if options.undo:
        return undo_setup(options.command_only)
    written = [command_file.slash_file(ME), *([] if options.command_only else command_file.terminal_files(ME))]
    for one in written:
        one.check()
    for one in written:
        one.add()
    if not options.command_only:
        store.write_setup(ME)
        print("Type yaana in a new terminal to start." if command_file.is_on_path()
              else f"Add {command_file.terminal_folder()} to your PATH, then type yaana in a new terminal.")
    print("Type /init-yaana in a new Claude Code session to open the page. To let Claude Code use what Yaana knows, choose Assistant there.")


def options_from(args: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="yaana", usage=HELP)
    commands = parser.add_subparsers(dest="command")
    setup = commands.add_parser("setup")
    setup.add_argument("--command-only", action="store_true")
    setup.add_argument("--undo", action="store_true")
    read = commands.add_parser("read")
    for name in ("--yes", "--by-itself", "--quietly"):
        read.add_argument(name, action="store_true")
    switch = commands.add_parser("background")
    switch.add_argument("turn", nargs="?", choices=("on", "off"))
    switch.add_argument("--yes", action="store_true")
    commands.add_parser("list")
    commands.add_parser("wrong").add_argument("number", type=int)
    commands.add_parser("undo")
    join = commands.add_parser("join")
    join.add_argument("project")
    join.add_argument("into")
    commands.add_parser("split").add_argument("project")
    commands.add_parser("history").add_argument("--all", action="store_true")
    commands.add_parser("open").add_argument("--in-background", action="store_true")
    commands.add_parser("status")
    commands.add_parser("import").add_argument("file", type=Path)
    server = commands.add_parser("mcp")
    server.add_argument("--folder", default=".")
    server.add_argument("--no-instructions", action="store_true")
    return parser.parse_args(args)


def run_in_terminal(options: argparse.Namespace) -> int:
    from yaana import terminal
    actions = {None: terminal.home, "read": lambda: terminal.read(options.yes), "list": terminal.show_list,
               "background": lambda: terminal.set_background(options.turn, options.yes), "undo": terminal.undo,
               "wrong": lambda: terminal.mark_wrong(options.number), "history": lambda: terminal.show_history(options.all)}
    return actions[options.command]()


def run(options: argparse.Namespace) -> int:
    if options.command == "setup":
        set_up(options)
    elif options.command == "status":
        print_status()
    elif options.command == "join":
        store.join_project(options.project, options.into)
        print(f"{options.project} now counts as {options.into}. yaana split {options.project} takes that back.")
    elif options.command == "split":
        store.join_project(options.project, None)
        print(f"{options.project} is a project of its own.")
    elif options.command == "import":
        return 0 if import_file(options.file) else 1
    elif options.command == "mcp":
        from yaana.assistant import tools
        tools.serve(options.folder, not options.no_instructions)
    elif options.command == "read" and options.by_itself:
        background.start(ME)
    elif options.command == "read" and options.quietly:
        background.read_quietly()
    elif options.command == "open" and options.in_background:
        print(command_file.open_in_background(ME))
    elif options.command == "open":
        from yaana.web import page
        page.open_page()
    else:
        return run_in_terminal(options)
    return 0


def main(args: list[str]) -> int:
    if args[:1] == ["context"]:
        print_context(args[2] if args[1:2] == ["--folder"] and len(args) > 2 else None)
        return 0
    options = options_from(args)
    if options.command != "mcp":
        # a terminal or a pipe may not know every letter
        sys.stdout.reconfigure(errors="replace")
    try:
        return run(options)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Yaana could not do that: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
