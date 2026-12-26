import argparse
import json
import sqlite3
import sys
from pathlib import Path

import command_file
import store

HELP = """brain.py setup                       add /init-brain to Claude Code, and let other programs find Brain
brain.py setup --command-only        only add /init-brain
brain.py setup --undo                take both away again; what Brain learned stays
brain.py open                        see what Brain knows, and let it read new conversations
brain.py status                      what is stored and where
brain.py import <file>               add statements and words from a JSON file
brain.py context --folder <path>     print what an assistant is told about you, as JSON
brain.py mcp [--folder <path>]       run the tool server that an assistant starts by itself"""
ME = [sys.executable, str(Path(__file__).resolve())]


# another program reads this output, so it is JSON whatever goes wrong
def print_context() -> None:
    try:
        answer = {"text": store.context_text()}
    except (OSError, ValueError, sqlite3.Error) as error:
        answer = {"text": "", "problem": str(error)}
    print(json.dumps(answer))


def print_status() -> bool:
    print(f"Everything is in {store.home()}, on this computer only.")
    rows = store.memories()
    for name, kinds in (("About you", ("preference",)), ("Your words", ("word",)), ("Project facts", store.KINDS)):
        some = [row for row in rows if row["kind"] in kinds and row["answer"] != "wrong"]
        print(f"{name}: {sum(row['used'] for row in some)} in use, {sum(not row['used'] and not row['past'] for row in some)} still learning.")
    print("Your assistant sees only what is in use. Nothing here waits for you.")
    return True


def import_file(path: Path) -> bool:
    added, repeated, refused = store.import_file(path)
    print(f"{added} added, {repeated} already there, {len(refused)} refused.")
    for reason in refused:
        print(reason)
    return not refused


def set_up(options: argparse.Namespace) -> None:
    app = store.home() / "app.json"
    if options.undo:
        removed = command_file.remove()
        if not options.command_only:
            app.unlink(missing_ok=True)
        print(f"{'/init-brain is removed.' if removed else 'There was no /init-brain of Brain.'} What Brain learned is still in {store.home()}.")
        return
    if not options.command_only:
        store.write_setup(ME)
        print(f"Saved {app}, so that other programs can find Brain.")
    command_file.add(ME)
    print("Type /init-brain in a new Claude Code session to open Brain. To let Claude Code use what Brain knows, open it and choose Assistant.")


def options_from(args: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="brain.py", usage=HELP)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup")
    setup.add_argument("--command-only", action="store_true")
    setup.add_argument("--undo", action="store_true")
    commands.add_parser("open").add_argument("--in-background", action="store_true")
    commands.add_parser("status")
    commands.add_parser("import").add_argument("file", type=Path)
    server = commands.add_parser("mcp")
    server.add_argument("--folder", default=".")
    server.add_argument("--no-instructions", action="store_true")
    return parser.parse_args(args)


def run(options: argparse.Namespace) -> bool:
    if options.command == "setup":
        set_up(options)
    elif options.command == "status":
        return print_status()
    elif options.command == "import":
        return import_file(options.file)
    elif options.command == "mcp":
        import tools
        tools.serve(options.folder, not options.no_instructions)
    elif options.in_background:
        print(command_file.open_in_background(ME))
    else:
        import page
        page.open_page()
    return True


def main(args: list[str]) -> int:
    if args[:1] == ["context"]:
        print_context()
        return 0
    options = options_from(args)
    try:
        return 0 if run(options) else 1
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Brain could not do that: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
