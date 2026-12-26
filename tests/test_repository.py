import subprocess

from tests.helpers import WithHome
from yaana.memory.repository import plain_address, project_of


class Repositories(WithHome):
    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "protocol.file.allow=always", *args],
                       check=True, capture_output=True, cwd=self.top)

    def test_worktrees_and_clones_share_a_key(self):
        self.git("init", "-q", "main")
        self.git("-C", "main", "commit", "-q", "--allow-empty", "-m", "x")
        self.git("-C", "main", "worktree", "add", "-q", "../tree")
        self.git("clone", "-q", "main", "copy")
        (self.top / "tree" / "deep").mkdir()
        keys = {project_of(str(self.top / name))[0] for name in ("main", "tree", "tree/deep", "copy")}
        self.assertEqual(len(keys), 1)
        self.assertNotEqual(keys, {project_of(str(self.project))[0]})
        self.git("-C", "main", "remote", "add", "origin", "https://ann:hidden@example.com/Team/Thing.git")
        self.git("clone", "-q", "main", "second")
        self.git("-C", "second", "remote", "set-url", "origin", "git@example.com:team/thing.git")
        keys = {project_of(str(self.top / name))[0] for name in ("main", "tree", "copy", "second")}
        self.assertEqual(len(keys), 1)
        self.assertNotIn("hidden", str(keys))

    def test_logins_and_ports_are_dropped(self):
        for address in ("https://ann:pw@example.com/team/thing.git", "ssh://git@example.com:2222/team/thing", "git@example.com:team/thing.git",
                        "https://example.com/team/thing/?token=x"):
            self.assertEqual(plain_address(address), "example.com/team/thing")
