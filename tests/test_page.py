import contextlib
import http.client
import io
import json
import socket
import threading
import time
import unittest
from unittest import mock

from tests.helpers import WithHome
from yaana.learning import journal
from yaana.memory import store
from yaana.web import page


def http_status(server, path):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=20)
    connection.request("GET", "/yaana" + path)
    status = connection.getresponse().status
    connection.close()
    return status


class Page(WithHome):
    def setUp(self):
        super().setUp()
        self.server = page.PageServer()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, path, body=None, **changed):
        host = self.server.address.removeprefix("http://")
        headers = {"Host": host, "Cookie": self.server.session}
        if body is not None:
            headers |= {"Origin": self.server.address, "Content-Type": "application/json"}
        headers |= {name.replace("_", "-"): value for name, value in changed.items()}
        connection = http.client.HTTPConnection(host, timeout=20)
        connection.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body),
                           {name: value for name, value in headers.items() if value is not None})
        answer = connection.getresponse()
        text = answer.read().decode()
        connection.close()
        return answer.status, text

    def test_refuses_strangers(self):
        self.see("a", "Prefers short answers")
        body = {"ids": [store.memories()[0]["id"]], "answer": "right"}
        for path, sent, changed in (
                ("/state", None, {"Cookie": None}), ("/state", None, {"Cookie": "wrong"}),
                ("/state", None, {"Cookie": "é"}), ("/", None, {"Host": "evil.example"}),
                ("/state", None, {"Host": f"localhost:{self.server.server_address[1]}"}),
                ("/answer", body, {"Cookie": None}), ("/answer", body, {"Host": "evil.example"}),
                ("/answer", body, {"Origin": "http://evil.example"}), ("/answer", body, {"Origin": None}),
                ("/answer", body, {"Content_Type": "text/plain"})):
            with self.subTest(path=path, changed=changed):
                status, text = self.ask(path, sent, **changed)
                self.assertEqual(status, 403)
                self.assertNotIn("Prefers", text)
        self.assertEqual(store.memories()[0]["answer"], None)

    def test_a_refusal_arrives_when_the_rest_is_sent_late(self):
        with socket.create_connection(self.server.server_address, timeout=20) as connection:
            connection.sendall(b"POST /yaana/answer HTTP/1.1\r\nHost: evil.example\r\nContent-Length: 2\r\n\r\n")
            time.sleep(0.2)
            connection.sendall(b"{}")
            time.sleep(0.2)
            self.assertIn(b" 403 ", connection.recv(100))

    def test_the_opened_link_works_once(self):
        host = self.server.address.removeprefix("http://")

        def follow(code):
            connection = http.client.HTTPConnection(host, timeout=20)
            connection.request("GET", f"/yaana/open?code={code}")
            answer = connection.getresponse()
            answer.read()
            connection.close()
            return answer
        code = self.server.code
        self.assertEqual(follow("wrong").status, 403)
        first = follow(code)
        cookie = first.headers["Set-Cookie"]
        self.assertEqual((first.status, first.headers["Location"]), (303, "/yaana/"))
        self.assertTrue(cookie.endswith("; Path=/yaana/; HttpOnly; SameSite=Strict"))
        self.assertEqual(self.ask("/yaana/state", Cookie=cookie.split(";")[0])[0], 200)
        self.assertEqual(self.ask("/yaana/state", Cookie=f"other=1; {self.server.session}")[0], 200)
        again = follow(code)
        self.assertEqual((again.status, again.headers["Set-Cookie"]), (403, None))
        self.assertEqual(follow("").status, 403)

    def test_the_address_is_printed_only_without_a_browser(self):
        for opened in (True, False):
            shown = io.StringIO()
            with (mock.patch("webbrowser.open", return_value=opened) as browser, contextlib.redirect_stdout(shown),
                  mock.patch.object(page.PageServer, "timeout", 0.05)):
                page.open_page()
            address = browser.call_args[0][0]
            self.assertIn("/yaana/open?code=", address)
            self.assertEqual(address in shown.getvalue(), not opened)
            self.assertEqual("127.0.0.1" in shown.getvalue(), not opened)

    def told(self):
        return "\n".join(json.loads(self.ask("/state")[1])["told_in"].values())

    def test_answers_and_undo(self):
        self.see("a", "Prefers short answers", "said")
        ids = [store.memories()[0]["id"]]
        for given, told in (("wrong", False), (None, True), ("right", True), ("sometimes", True), ("wrong", False)):
            self.assertEqual(self.ask("/answer", {"ids": ids, "answer": given})[0], 200)
            self.assertEqual("Prefers" in self.told(), told)
        for body, status in (({"ids": ids, "answer": "maybe"}, 409), ({"ids": ["gone"], "answer": "right"}, 409), ({"ids": ids}, 400), ({}, 400), ({"ids": [["x"]], "answer": None}, 409)):
            with self.subTest(body):
                self.assertEqual(self.ask("/answer", body)[0], status)

    def test_skip_and_erase(self):
        for chat in ("a", "b"):
            self.see(chat, "Prefers tea")
        self.assertEqual(self.ask("/skip", {"ids": [store.memories()[0]["id"]]})[0], 200)
        self.assertEqual(store.questions(), [])
        self.assertEqual(self.ask("/erase", {})[0], 409)
        self.assertEqual(len(store.memories()), 1)
        self.assertEqual(self.ask("/erase", {"confirmed": True})[0], 200)
        self.assertEqual(store.memories(), [])

    def test_a_damaged_database_is_said_on_the_page(self):
        store.home().mkdir()
        store.database_file().write_text("no database", encoding="utf-8")
        found = json.loads(self.ask("/state")[1])
        self.assertEqual((found["memories"], len(found["problems"])), ([], 1))
        self.assertIn("damaged", found["problems"][0])
        self.assertEqual(self.ask("/map", {"path": [], "page": 0, "narrow": False})[0], 200)

    def test_the_map(self):
        self.see("a", "Ship in March", "said", kind="goal")
        [row] = store.memories()
        home = "project:" + row["project"]
        seen = json.loads(self.ask("/map", {"path": [home, row["id"]], "page": 0, "narrow": False})[1])
        self.assertEqual((seen["here"]["id"], [item["id"] for item in seen["items"]]), (row["id"], [home]))
        for body in ({"path": []}, {"path": None, "page": 0, "narrow": False}, {"path": [], "page": "1", "narrow": False}):
            with self.subTest(body):
                self.assertEqual(self.ask("/map", body)[0], 400)
        self.assertEqual(self.ask("/map", {"path": [], "page": 0, "narrow": False}, Cookie=None)[0], 403)

    def test_the_page_loads_only_its_own_files(self):
        for name in ("page.html", "page.css", "page.js", "parts.js", "engram.css"):
            text = (page.STATIC / name).read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
            self.assertNotRegex(text, r"https?:|url\(//|innerHTML|eval\(", name)
        for path in page.FILES:
            self.assertEqual(http_status(self.server, path), 200)

    def test_says_how_much_is_unread(self):
        self.assertEqual({part: json.loads(self.ask("/reading")[1])[part] for part in ("chats", "read", "unread", "up_to")}, {"chats": 0, "read": 0, "unread": 0, "up_to": None})

    def read_with(self, run):
        with mock.patch("yaana.learning.reading.run", run):
            lines = self.ask("/read", {})[1].splitlines()
        return [json.loads(line) for line in lines]

    def test_reading_reports_each_step_and_stops(self):
        def run(how, on_progress):
            self.assertEqual(how, "page")
            on_progress(1, 2)
            self.see("new", "Prefers tea", "said")
            for chat in ("a", "b"):
                self.see(chat, "Likes tabs")
            return {"chats": 2, "refused": 0, "problem": ""}

        def stopped(how, on_progress):
            self.ask("/stop", {})
            on_progress(1, 2)

        def broken(how, on_progress):
            raise RuntimeError("words of a conversation")
        self.see("before", "Wants tests", "said")
        step, last = self.read_with(run)
        result = last["result"]
        self.assertEqual((step, result["chats"], result["learning"]), ({"step": [1, 2]}, 2, 1))
        self.assertEqual([row["text"] for row in result["learned"]], ["Prefers tea"])
        self.assertEqual([row["text"] for question in result["questions"] for row in question["memories"]], ["Likes tabs"])
        self.assertEqual(self.read_with(run)[1]["result"]["learned"], [])
        self.assertTrue(self.read_with(stopped)[0]["result"]["stopped"])
        self.assertEqual(self.read_with(broken)[0]["result"]["problem"], "Reading stopped: RuntimeError")

    def test_erase_forgets_what_was_read_but_not_during_reading(self):
        with journal.a_reading("page"):
            pass
        with store.only_reader():
            self.assertEqual(self.ask("/erase", {"confirmed": True})[0], 409)
        self.assertTrue(journal.has_started())
        self.assertEqual(self.ask("/erase", {"confirmed": True})[0], 200)
        self.assertFalse(journal.has_started())


class Unused(WithHome):
    def test_stops_by_itself(self):
        with mock.patch.object(page.PageServer, "timeout", 0.05):
            server = page.PageServer()
            self.addCleanup(server.server_close)
            waiting = threading.Thread(target=server.serve_until_unused, daemon=True)
            waiting.start()
            waiting.join(5)
        self.assertFalse(waiting.is_alive())


if __name__ == "__main__":
    unittest.main()
