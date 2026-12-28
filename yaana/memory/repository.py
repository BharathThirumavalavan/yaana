import hashlib
import re
from pathlib import Path

LOCAL_ADDRESS = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/.~]|file://)")


def git_folder_at(folder: Path) -> Path | None:
    dot_git = folder / ".git"
    if dot_git.is_dir():
        return dot_git
    if not dot_git.is_file():
        return folder if (folder / "HEAD").is_file() and (folder / "objects").is_dir() else None
    pointer = dot_git.read_text(encoding="utf-8", errors="replace").strip()
    if not pointer.startswith("gitdir:"):
        return None
    own = folder / pointer.removeprefix("gitdir:").strip()
    shared = own / "commondir"
    return own / shared.read_text(encoding="utf-8").strip() if shared.is_file() else own


def git_folder(folder: Path) -> Path | None:
    for place in (folder, *folder.parents):
        found = git_folder_at(place)
        if found:
            return found.resolve()
    return None


def origin_address(git: Path) -> str | None:
    config = git / "config"
    if not config.is_file():
        return None
    in_origin = False
    for line in config.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("["):
            in_origin = re.match(r'\s*\[remote\s+"origin"\]', line, re.I) is not None
        setting = re.match(r'\s*url\s*=\s*"?([^"]+?)"?\s*$', line, re.I)
        if in_origin and setting:
            return setting[1].replace("\\\\", "\\")
    return None


# the ssh and https addresses of one repository become the same "host/owner/name", with no login or port
def plain_address(address: str) -> str:
    address = re.split(r"[?#]", address)[0]
    scheme, separator, rest = address.partition("://")
    if separator:
        host, _, path = rest.partition("/")
        host = re.sub(r":\d*$", "", host.rsplit("@", 1)[-1])
    else:
        host, _, path = address.rsplit("@", 1)[-1].partition(":")
    return f"{host}/{path.strip('/').removesuffix('.git')}".lower()


# a folder made for one task often holds worktrees of several repositories, and no repository of its own.
# It belongs to the folder that holds the repositories themselves
def home_of_worktrees(folder: Path) -> Path | None:
    try:
        held = [(child, git_folder_at(child)) for child in folder.iterdir() if (child / ".git").exists()]
    except OSError:
        return None
    homes = {git.resolve().parent.parent if git and (child / ".git").is_file() else folder for child, git in held}
    return homes.pop() if len(homes) == 1 and folder not in homes else None


# a clone made from a folder belongs to the repository in that folder
def identity(folder: Path) -> tuple[str, str]:
    seen = set()
    place = folder.resolve()
    if not git_folder(place):
        place = home_of_worktrees(place) or place
    while True:
        git = git_folder(place)
        root = place if git is None else git.parent if git.name == ".git" else git
        address = origin_address(git) if git and git not in seen else None
        if not address:
            return root.name.removesuffix(".git") or "project", root.as_posix()
        if not LOCAL_ADDRESS.match(address):
            plain = plain_address(address)
            return plain.rsplit("/", 1)[-1], plain
        seen.add(git)
        source = (root / Path(address.removeprefix("file://")).expanduser()).resolve()
        if not source.is_dir():
            return source.name.removesuffix(".git"), source.as_posix()
        place = source


def project_of(folder: str | None) -> tuple[str, str]:
    if not folder:
        return "no-project", "No project"
    name, address = identity(Path(folder))
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "project"
    return f"{slug}-{hashlib.sha256(address.casefold().encode()).hexdigest()[:12]}", name
