import sys
from pathlib import Path

from shop.adapters.files import read_cents
from shop.domain.price import total


def main() -> None:
    print(total(read_cents(Path(sys.argv[1])), int(sys.argv[2])))
