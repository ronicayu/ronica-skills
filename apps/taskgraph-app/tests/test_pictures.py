"""Which links of a decision are pictures, and what the app takes from `gh`."""
import subprocess
import sys
from types import SimpleNamespace

import pytest

from conftest import APP

sys.path.insert(0, str(APP / "server"))
from taskgraph_app.pictures import MAX_PICTURE, PictureError, Pictures, Place, endpoint, links_in  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20
PLACE = Place("o", "r", "main", "a.png")


@pytest.mark.parametrize("text, found", [
    ("[look](https://github.com/o/r/blob/main/docs/a.png) here", {"https://github.com/o/r/blob/main/docs/a.png": Place("o", "r", "main", "docs/a.png")}),
    ("https://github.com/o/r/raw/v1.2/a%20b.JPG?raw=true。", {"https://github.com/o/r/raw/v1.2/a%20b.JPG?raw=true": Place("o", "r", "v1.2", "a b.JPG")}),
    ("https://github.com/o/r/blob/main/a.png https://github.com/o/r/blob/main/b.webp", {
        "https://github.com/o/r/blob/main/a.png": PLACE, "https://github.com/o/r/blob/main/b.webp": Place("o", "r", "main", "b.webp")}),
    ("https://github.com/o/r/blob/main/a.svg https://github.com/o/r/blob/main/a.pdf", {}),
    ("https://evil.example/o/r/blob/main/a.png http://github.com/o/r/blob/main/a.png", {}),
    ("https://github.com/o/r/blob/main/../../../user/a.png https://github.com/o/r/blob/main/%2e%2e/a.png https://github.com/o/../blob/main/a.png", {}),
    (None, {}),
])
def test_links_in(text, found):
    assert links_in([text]) == found


def test_the_endpoint_quotes_what_the_link_holds():
    assert endpoint(Place("o", "r", "a&b", "x y/ä?#.png")) == "repos/o/r/contents/x%20y/%C3%A4%3F%23.png?ref=a%26b"


@pytest.mark.parametrize("data, kind", [
    (PNG, "image/png"), (b"\xff\xd8\xff\xe0", "image/jpeg"), (b"GIF89a..", "image/gif"), (b"RIFF\0\0\0\0WEBPVP8 ", "image/webp")])
def test_the_type_comes_from_the_content(data, kind):
    assert Pictures(lambda *a, **k: SimpleNamespace(returncode=0, stdout=data)).read(PLACE, {}) == (data, kind)


def raises(error):
    def run(*a, **k):
        raise error
    return run


@pytest.mark.parametrize("run", [
    lambda *a, **k: SimpleNamespace(returncode=1, stdout=PNG),
    lambda *a, **k: SimpleNamespace(returncode=0, stdout=b"<html><script>"),
    lambda *a, **k: SimpleNamespace(returncode=0, stdout=PNG + b"x" * MAX_PICTURE),
    raises(FileNotFoundError()), raises(subprocess.TimeoutExpired("gh", 1)),
])
def test_what_is_no_picture_is_an_error(run):
    with pytest.raises(PictureError):
        Pictures(run).read(PLACE, {})
