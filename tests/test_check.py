import unittest

from yaana.memory import check


class Checks(unittest.TestCase):
    def test_refuses_private_parts(self):
        joined = "sk-" + "test-" + "a1B2c3D4" * 3
        for text in (joined, "NAME_API_KEY=abcdefgh", "DB_PASSWORD=sunflower", "AWS_SECRET_ACCESS_KEY: abcdefgh",
                     "password: hunter2!", "the password for staging is sunflower", "my password is sunflower", "my pin 123456",
                     "Cookie: session=abcdef", "id 123e4567-e89b-12d3-a456-426614174000", "hash 0f3a9b7c1d2e4f56",
                     "see https://example.com/a?sig=abc", "postgres://ann:pw@db/x", "Bearer abcdefghijklmnop123",
                     "write to ann@example.com", "log in as ann@server", "call +91 98765 43210", "card 4111 1111 1111 1111",
                     "card 4111111111111111", "the server is 192.168.1.20", "it is in C:\\Users\\ann\\notes", "see /home/ann/x",
                     "D:/work/thing is the folder", "12 Green Hill Road", "pass\u200bword: hunter2!", "ｐａｓｓｗｏｒｄ: hunter2!"):
            with self.subTest(text), self.assertRaises(check.Refused):
                check.about_a_project(text)

    def test_refuses_this_account(self):
        for name in check.names_of_this_computer():
            with self.assertRaises(check.Refused):
                check.about_a_project(f"The folder belongs to {name}")

    def test_keeps_ordinary_rules(self):
        for text in ("The password is never stored, only its hash", "Access tokens expire after 15 minutes",
                     "Open port 9000 from 2026-12-24 to 2026-12-31", "Use skill-based-routing-for-agents in version 2",
                     "The server listens on 127.0.0.1 only", "Screens are 1080 by 1920", "Install vite@latest", "Docs are at https://example.com/docs",
                     "The health check answers within 1 second", "Users see their salary slip as a PDF", "Token counts stay under 4000"):
            with self.subTest(text):
                self.assertEqual(check.about_a_project(text), text)

    def test_refuses_words_about_a_person(self):
        for text in ("Has anxiety", "Is religious", "Has a low salary", "Is often angry", "Is impatient"):
            with self.subTest(text), self.assertRaises(check.Refused):
                check.about_the_user(text)
        with self.assertRaises(check.Refused):
            check.about_a_project("The user is stressed about the launch")

    def test_length(self):
        self.assertEqual(len(check.about_the_user("a " * 99 + "bc")), 200)
        with self.assertRaisesRegex(check.Refused, "201 characters"):
            check.about_the_user("a " * 100 + "b")
