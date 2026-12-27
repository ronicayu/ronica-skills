"""The pictures that a decision links to in a GitHub repository. The browser cannot read those of a private repository, so the
app reads them with the owner's `gh`. A request names a decision and a link, and only a link that stands in that decision is read."""
from __future__ import annotations

import re
import subprocess
import threading
from typing import Callable, NamedTuple
from urllib.parse import quote, unquote

MAX_PICTURE = 10 * 1024 * 1024
GH_TIMEOUT = 20.0
AT_ONCE = 4
LINK = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)/(?:blob|raw)/([^/\s?#()<>\"]+)/([^\s?#()<>\"]+\.(?:png|jpe?g|gif|webp))(?:\?raw=(?:true|1))?(?![\w%/])", re.IGNORECASE)
KINDS = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))


class PictureError(Exception):
    pass


class Place(NamedTuple):
    owner: str
    repo: str
    ref: str
    path: str


def links_in(texts) -> dict[str, Place]:
    """The picture links of the texts, as they are written, and the file that each one names. A branch with a "/" is not supported."""
    found = {}
    for text in texts:
        for m in LINK.finditer(text or ""):
            path = unquote(m[4])
            if m[2] not in (".", "..") and not any(part in ("", ".", "..") for part in path.split("/")):
                found[m[0]] = Place(m[1], m[2], unquote(m[3]), path)
    return found


def kind_of(data: bytes) -> str | None:
    """The type by the content: the name of a file in a repository proves nothing."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for head, kind in KINDS if data.startswith(head)), None)


def endpoint(place: Place) -> str:
    return f"repos/{place.owner}/{place.repo}/contents/{quote(place.path, safe='/')}?ref={quote(place.ref, safe='')}"


class Pictures:
    def __init__(self, run: Callable = subprocess.run):
        self.run = run
        self.slots = threading.BoundedSemaphore(AT_ONCE)

    def read(self, place: Place, env: dict) -> tuple[bytes, str]:
        argv = ["gh", "api", "-H", "Accept: application/vnd.github.raw", endpoint(place)]
        with self.slots:
            try:
                done = self.run(argv, capture_output=True, env=env, timeout=GH_TIMEOUT)
            except FileNotFoundError:
                raise PictureError("gh is not installed")
            except (OSError, subprocess.SubprocessError):
                raise PictureError("gh did not answer")
        if done.returncode != 0:
            raise PictureError("GitHub did not give the picture")
        kind = kind_of(done.stdout)
        if kind is None or len(done.stdout) > MAX_PICTURE:
            raise PictureError("the file is no picture, or it is too large")
        return done.stdout, kind
