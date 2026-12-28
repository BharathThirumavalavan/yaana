import hmac
import json
import secrets
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from yaana import ME
from yaana.learning import journal
from yaana.memory import memory_map, store

STATIC = Path(__file__).resolve().parent / "static"
FILES = {"/": ("page.html", "text/html"), "/page.css": ("page.css", "text/css"), "/page.js": ("page.js", "text/javascript"),
         "/engram.css": ("engram.css", "text/css"), "/parts.js": ("parts.js", "text/javascript"),
         "/fonts/Unbounded.woff2": ("fonts/Unbounded.woff2", "font/woff2"),
         "/fonts/HankenGrotesk.woff2": ("fonts/HankenGrotesk.woff2", "font/woff2")}
# a cookie goes to every port of this computer, but only for addresses under its path
ROOT = "/yaana"
SECURITY = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; font-src 'self'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'")
MAX_BODY_BYTES = 100_000
STOP_AFTER_SECONDS = 15 * 60


# forward slashes work in every shell
def attach_command() -> str:
    program, script = (Path(part).as_posix() for part in ME)
    return f'claude mcp add --scope user yaana -- "{program}" "{script}" mcp'


def state() -> dict:
    parts, problems = {"memories": [], "projects": {}, "told": ""}, []
    told_in = {}
    for name, read in (("memories", store.memories), ("projects", store.project_names), ("told", store.context_text)):
        try:
            parts[name] = read()
        except store.Problem as problem:
            problems.append(str(problem))
    for key in parts["projects"]:
        lines = store.told_in(parts["memories"], key)
        told_in |= {key: "\n".join(lines)} if lines else {}
    return {**parts, "told_in": told_in, "days_needed": store.DAYS_FOR_A_FACT, "problems": list(dict.fromkeys(problems)), "home": str(store.home()), "attach": attach_command()}


def what_can_be_read() -> dict:
    from yaana.learning import extract
    rows = journal.look()
    return {"chats": len(rows), **journal.progress(rows), "ready": extract.is_ready()}


# what a reading left behind, and at most two questions the user may skip
def what_changed(before: set[str]) -> dict:
    rows = store.memories()
    return {"learned": [row for row in rows if row["used"] and row["id"] not in before],
            "learning": sum(not row["used"] and not row["past"] and row["answer"] is None for row in rows), "questions": store.questions()}


class PageServer(ThreadingHTTPServer):
    daemon_threads = True
    timeout = STOP_AFTER_SECONDS

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server_address[1]}"
        self.session = f"yaana-{self.server_address[1]}={secrets.token_urlsafe(32)}"
        self.code: str | None = secrets.token_urlsafe(32)
        self.unused = False
        self.using_code = threading.Lock()
        self.reading = threading.Lock()
        self.stop_reading = threading.Event()

    # taking the code out in one step lets only the first of two requests in
    def use_code(self, code: str) -> bool:
        with self.using_code:
            fits = self.code is not None and hmac.compare_digest(code.encode(), self.code.encode())
            self.code = None if fits else self.code
        return fits

    def handle_timeout(self) -> None:
        self.unused = not self.reading.locked()

    def serve_until_unused(self) -> None:
        while not self.unused:
            self.handle_request()


class Handler(BaseHTTPRequestHandler):
    server: PageServer
    timeout = 30

    def do_GET(self) -> None:
        if self.headers.get("Host") != self.server.address.removeprefix("http://"):
            return self.refuse()
        place, _, code = self.path.removeprefix(ROOT).partition("?code=")
        if place == "/open":
            return self.let_in() if self.server.use_code(code) else self.refuse()
        if place in FILES:
            name, kind = FILES[place]
            return self.send((STATIC / name).read_bytes(), kind if kind.startswith("font/") else f"{kind}; charset=utf-8")
        if not self.has_session():
            return self.refuse()
        action = {"/state": state, "/reading": what_can_be_read}.get(place)
        return self.run_action(action)

    def may_send(self) -> bool:
        size = self.headers.get("Content-Length", "")
        return (self.headers.get("Host") == self.server.address.removeprefix("http://")
                and self.headers.get("Origin") == self.server.address and self.has_session()
                and self.headers.get("Content-Type") == "application/json"
                and size.isascii() and size.isdigit() and int(size) <= MAX_BODY_BYTES)

    def do_POST(self) -> None:
        if not self.may_send():
            return self.refuse()
        try:
            given = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        except ValueError:
            given = None
        if not isinstance(given, dict):
            return self.reply({"problem": "The page sent something that cannot be read."}, 400)
        place = self.path.removeprefix(ROOT)
        if place == "/read":
            return self.read_conversations()
        action = {"/map": self.map, "/answer": self.answer, "/skip": self.skip, "/erase": self.erase, "/stop": self.stop}.get(place)
        return self.run_action(action and (lambda: action(given)))

    def has_session(self) -> bool:
        cookies = self.headers.get("Cookie", "").split("; ")
        return any(hmac.compare_digest(cookie.encode(), self.server.session.encode()) for cookie in cookies)

    def let_in(self) -> None:
        self.send_response(303)
        self.send_header("Location", f"{ROOT}/")
        self.send_header("Set-Cookie", f"{self.server.session}; Path={ROOT}/; HttpOnly; SameSite=Strict")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def refuse(self) -> None:
        self.close_connection = True
        self.reply({"problem": "Refused. Open Yaana again with its open command."}, 403)
        # Windows throws the answer away when a connection is closed with something still unread
        size = self.headers.get("Content-Length", "")
        if size.isascii() and size.isdigit():
            self.rfile.read(min(int(size), MAX_BODY_BYTES))

    def run_action(self, action: object) -> None:
        if not action:
            return self.reply({"problem": "There is no such page."}, 404)
        try:
            self.reply(action())
        except (KeyError, TypeError) as error:
            self.reply({"problem": f"The page left something out: {error}"}, 400)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.reply({"problem": str(error)}, 409)

    def map(self, given: dict) -> dict:
        now = state()
        return memory_map.look(now["memories"], now["projects"], given["path"], given["page"], given["narrow"] is True)

    def answer(self, given: dict) -> dict:
        store.answer(given["ids"], given["answer"])
        return {}

    def skip(self, given: dict) -> dict:
        store.skip(given["ids"])
        return {}

    def erase(self, given: dict) -> dict:
        if given.get("confirmed") is not True:
            raise store.Problem("Nothing was erased: it was not confirmed.")
        with store.only_reader():
            store.erase_everything()
        return {}

    def stop(self, given: dict) -> dict:
        self.server.stop_reading.set()
        return {}

    # the answer stays open and gets one JSON line per step, so the page never has to ask again
    def read_conversations(self) -> None:
        if not self.server.reading.acquire(blocking=False):
            return self.reply({"problem": "Yaana is already reading. Wait for it, or pause it."}, 409)
        self.server.stop_reading.clear()
        try:
            self.start_answer(200, "application/x-ndjson")
            self.send_line({"result": self.run_reading()})
        except ConnectionError:
            self.close_connection = True
        finally:
            self.server.reading.release()

    def run_reading(self) -> dict:
        try:
            before = {row["id"] for row in store.memories() if row["used"]}
            return {**self.read_with_claude(), **what_changed(before)}
        except ConnectionError:
            raise
        except (OSError, ValueError, sqlite3.Error) as error:
            return {"problem": str(error)}

    def read_with_claude(self) -> dict:
        try:
            from yaana.learning import reading
            return reading.run("page", self.on_progress)
        except journal.Paused:
            return {"stopped": True}
        except ConnectionError:
            raise
        except store.Problem as problem:
            return {"problem": str(problem)}
        except Exception as error:
            return {"problem": f"Reading stopped: {type(error).__name__}"}

    def on_progress(self, *step: object) -> None:
        if self.server.stop_reading.is_set():
            raise journal.Paused
        self.send_line({"step": step})

    def send_line(self, content: dict) -> None:
        self.wfile.write(json.dumps(content).encode() + b"\n")
        self.wfile.flush()

    def reply(self, content: dict, code: int = 200) -> None:
        self.send(json.dumps(content).encode(), "application/json", code)

    def send(self, content: bytes, kind: str, code: int = 200) -> None:
        self.start_answer(code, kind, len(content))
        self.wfile.write(content)

    def start_answer(self, code: int, kind: str, length: int | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Content-Security-Policy", SECURITY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def log_message(self, *args: object) -> None:
        return


def open_page() -> None:
    server = PageServer()
    address = f"{server.address}{ROOT}/open?code={server.code}"
    # the address lets anyone who reads it in, so it is only shown when it is needed
    opened = webbrowser.open(address)
    # one line, because a program that opens the page in the background reads just that
    print(f"{'Yaana is open in your browser.' if opened else f'Open this address in your browser. It works once: {address}'} "
          f"It stops by itself after {STOP_AFTER_SECONDS // 60} minutes without use.", flush=True)
    try:
        server.serve_until_unused()
    finally:
        server.server_close()
