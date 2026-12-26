from pathlib import Path


def read_cents(path: Path) -> list[int]:
    return [int(line) for line in path.read_text(encoding="utf-8").split()]
