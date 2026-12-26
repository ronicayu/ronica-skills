import subprocess
from pathlib import Path


def test_the_command_prints_the_total(tmp_path: Path) -> None:
    prices = tmp_path / "prices.txt"
    prices.write_text("100\n99\n")
    done = subprocess.run(["shop", str(prices), "50"], capture_output=True, text=True, check=True)
    assert done.stdout == "99\n"
