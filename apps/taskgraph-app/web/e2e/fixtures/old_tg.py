"""A tg from before taskgraph 1.26.0: it has no `version` command, so argparse exits 2."""
import sys

print("usage: tg [-h] ...\ntg: error: argument command: invalid choice: 'version'", file=sys.stderr)
sys.exit(2)
