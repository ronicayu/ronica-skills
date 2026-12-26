"""A unit test that starts a process or opens a connection fails: it belongs in tests/integration."""

import sys

BLOCKED = ("subprocess.Popen", "os.system", "os.posix_spawn", "socket.connect", "sqlite3.connect")
_in_test = False


def _guard(event: str, args: tuple[object, ...]) -> None:
    if _in_test and event in BLOCKED:
        raise RuntimeError(
            f"a unit test must not use {event}; test the rule as a function, or move this test to tests/integration"
        )


sys.addaudithook(_guard)


def pytest_runtest_setup() -> None:
    global _in_test
    _in_test = True


def pytest_runtest_teardown() -> None:
    global _in_test
    _in_test = False
