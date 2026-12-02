import os
import plistlib
import shutil
import stat
import subprocess
import sys

import pytest

from conftest import APP, FAKE_TG, FakeTg

IGNORE = shutil.ignore_patterns("node_modules", "__pycache__", "test-results", "playwright-report", "web")


@pytest.fixture
def machine(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    steady = FakeTg(tmp_path / "steady-tg")  # a tg that is up to date, for the check at the end of every install
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "TASKGRAPH_APP_PYTHON": sys.executable, "TASKGRAPH_TG": str(FAKE_TG),
           "FAKE_TG_STATE": str(steady.folder), "TASKGRAPH_APP_TEST_ENV": "FAKE_TG_STATE"}

    def checkout(version):
        folder = tmp_path / f"checkout-{version}"
        if not folder.exists():
            shutil.copytree(APP, folder, ignore=IGNORE)
            (folder / "VERSION").write_text(version + "\n")
        return folder

    def run(folder, *args, **more):
        return subprocess.run(["bash", str(folder / "install" / "install.sh"), *args], capture_output=True, text=True, env={**env, **more})

    return home, checkout, run, env


def test_the_install_makes_a_versioned_copy_a_current_link_and_the_plist(machine, tmp_path):
    home, checkout, run, env = machine
    fake = FakeTg(tmp_path / "fake-tg")
    done = run(checkout("1.0.0"), FAKE_TG_STATE=str(fake.folder), TASKGRAPH_APP_TEST_ENV="FAKE_TG_STATE")
    assert done.returncode == 0, done.stdout + done.stderr
    app = home / ".taskgraph" / "app"
    target = os.readlink(app / "current")
    assert target.startswith("versions/1.0.0-")
    assert sorted(p.name for p in (app / "current").iterdir()) == ["VERSION", "dist", "server"]
    assert stat.S_IMODE((app / "versions").stat().st_mode) == 0o700 and stat.S_IMODE((app / "current").resolve().stat().st_mode) == 0o700
    plist = plistlib.loads((home / "Library" / "LaunchAgents" / "local.taskgraph-app.plist").read_bytes())
    assert plist["Label"] == "local.taskgraph-app"
    assert plist["ProgramArguments"] == [sys.executable, f"{home}/.taskgraph/app/current/server/taskgraph-app", "--port", "7777"]
    assert plist["EnvironmentVariables"]["PATH"] == f"{home}/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" and plist["EnvironmentVariables"]["LANG"] == "en_US.UTF-8"
    assert plist["WorkingDirectory"] == f"{home}/.taskgraph/app" and plist["KeepAlive"] is True and plist["RunAtLoad"] is True and plist["ThrottleInterval"] == 15
    assert plist["StandardOutPath"] == plist["StandardErrorPath"] == f"{home}/.taskgraph/app/app.log"
    assert "launchctl bootstrap" in done.stdout and "launchctl bootout gui/$UID/local.taskgraph-serve" in done.stdout and "kickstart -k" in done.stdout
    ran = subprocess.run([sys.executable, str(app / "current" / "server" / "taskgraph-app"), "--version"], capture_output=True, text=True)
    assert ran.stdout.strip() == "1.0.0"


def test_it_never_runs_launchctl_and_leaves_an_unchanged_plist_alone(machine, tmp_path):
    home, checkout, run, env = machine
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "launchctl").write_text(f"#!/bin/sh\necho called >> {tmp_path}/launchctl.log\n")
    (bin_dir / "launchctl").chmod(0o755)
    first = run(checkout("1.0.0"), PATH=f"{bin_dir}{os.pathsep}{env['PATH']}")
    plist = home / "Library" / "LaunchAgents" / "local.taskgraph-app.plist"
    before = plist.stat().st_mtime_ns
    second = run(checkout("1.0.1"), PATH=f"{bin_dir}{os.pathsep}{env['PATH']}")
    assert not (tmp_path / "launchctl.log").exists()
    assert "wrote" in first.stdout and "wrote" not in second.stdout and plist.stat().st_mtime_ns == before


def test_a_rollback_points_current_at_the_version_before_and_a_new_install_keeps_three(machine):
    home, checkout, run, env = machine
    app = home / ".taskgraph" / "app"
    for version in ("1.0.0", "1.0.1", "1.0.2", "1.0.3", "1.0.4"):
        run(checkout(version))
    assert sorted(p.name.split("-")[0] for p in (app / "versions").iterdir()) == ["1.0.2", "1.0.3", "1.0.4"]
    assert os.readlink(app / "current").startswith("versions/1.0.4-")
    done = run(checkout("1.0.4"), "--rollback")
    assert done.returncode == 0 and os.readlink(app / "current").startswith("versions/1.0.3-")
    assert "launchctl kickstart -k gui/$UID/local.taskgraph-app" in done.stdout
    assert (app / "current" / "VERSION").read_text().strip() == "1.0.3"


def test_a_rollback_without_an_earlier_version_says_so(machine):
    home, checkout, run, env = machine
    assert run(checkout("1.0.0"), "--rollback").returncode == 1
    run(checkout("1.0.0"))
    done = run(checkout("1.0.0"), "--rollback")
    assert done.returncode == 1 and "no earlier version" in done.stderr


def test_check_resolves_tg_lists_projects_and_names_each_problem(machine, tmp_path):
    home, checkout, run, env = machine
    fake = FakeTg(tmp_path / "fake-tg")
    (home / ".taskgraph").mkdir()
    (home / ".taskgraph" / "tasks.db").write_text("")
    fake.set(commands={"projects": [{"project": "vmt", "backend": "sqlite"}]})
    steer = {"FAKE_TG_STATE": str(fake.folder), "TASKGRAPH_APP_TEST_ENV": "FAKE_TG_STATE"}
    done = run(checkout("1.0.0"), "--check", **steer)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ok: 1 project(s): vmt (sqlite)" in done.stdout and "no GitHub project: gh is not needed" in done.stdout
    fake.update(exit={"projects": 2, "version": 2})
    done = run(checkout("1.0.0"), "--check", **steer)
    assert done.returncode == 1 and "problem: taskgraph is older than 1.26.0" in done.stdout
    done = run(checkout("1.0.0"), "--check", TASKGRAPH_TG="/nowhere/tg.py", HOME=str(tmp_path / "empty-home"))
    assert done.returncode == 1 and "problem: no tg found" in done.stdout


def test_a_second_rollback_goes_one_version_further_back_and_a_half_built_copy_is_never_a_target(machine):
    home, checkout, run, env = machine
    app = home / ".taskgraph" / "app"
    for version in ("1.0.0", "1.0.1", "1.0.2"):
        run(checkout(version))
    (app / "versions" / "9.9.9-nogit.tmp").mkdir()
    (app / "incoming.1").mkdir()
    assert run(checkout("1.0.2"), "--rollback").returncode == 0 and os.readlink(app / "current").startswith("versions/1.0.1-")
    assert run(checkout("1.0.2"), "--rollback").returncode == 0 and os.readlink(app / "current").startswith("versions/1.0.0-")
    done = run(checkout("1.0.2"), "--rollback")
    assert done.returncode == 1 and "no earlier version" in done.stderr and os.readlink(app / "current").startswith("versions/1.0.0-")


def test_installing_the_same_version_again_leaves_the_live_folder_alone(machine):
    home, checkout, run, env = machine
    app = home / ".taskgraph" / "app"
    folder = checkout("1.0.0")
    run(folder)
    live = os.readlink(app / "current")
    marker = app / live / "marker"
    marker.write_text("still here")
    second = run(folder)
    assert second.returncode == 0 and marker.read_text() == "still here"
    assert os.readlink(app / "current") == live + "-2" and (app / live).is_dir()
    assert "kickstart -k" in second.stdout


def test_a_home_with_xml_and_sed_characters_makes_a_valid_plist(tmp_path, machine):
    _, checkout, run, env = machine
    home = tmp_path / "a&b <c> #d"
    home.mkdir()
    done = run(checkout("1.0.0"), HOME=str(home))
    assert done.returncode == 0, done.stdout + done.stderr
    plist = plistlib.loads((home / "Library" / "LaunchAgents" / "local.taskgraph-app.plist").read_bytes())
    assert plist["ProgramArguments"][1] == f"{home}/.taskgraph/app/current/server/taskgraph-app" and plist["WorkingDirectory"] == f"{home}/.taskgraph/app"


def test_check_asks_tg_for_its_version_even_when_there_is_no_default_database(machine, tmp_path):
    home, checkout, run, env = machine
    fake = FakeTg(tmp_path / "fake-tg")
    steer = {"FAKE_TG_STATE": str(fake.folder), "TASKGRAPH_APP_TEST_ENV": "FAKE_TG_STATE"}
    done = run(checkout("1.0.0"), "--check", **steer)
    assert done.returncode == 0 and "ok: tg --json version: contract 1, taskgraph 1.26.0" in done.stdout
    assert [c["command"] for c in fake.calls()] == ["version"] and not (home / ".taskgraph" / "tasks.db").exists()
    assert fake.calls()[0]["env"]["TASKGRAPH_DB"] != str(home / ".taskgraph" / "tasks.db")
    fake.update(version={"contract": 2})
    done = run(checkout("1.0.0"), "--check", **steer)
    assert done.returncode == 1 and "problem:" in done.stdout


def test_a_second_app_on_the_port_names_who_holds_it(tmp_path):
    import http.server
    import threading
    import json as j

    for who, words in (("taskgraph", "launchctl bootout gui/$UID/local.taskgraph-serve"), ("taskgraph-app", "already running"), ("nginx", "something else")):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(j.dumps({"app": who}).encode())

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            done = subprocess.run([sys.executable, str(APP / "server" / "taskgraph-app"), "--port", str(server.server_address[1])], capture_output=True, text=True,
                                  env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]}, timeout=30)
        finally:
            server.shutdown()
        assert done.returncode == 1 and words in done.stderr, (who, done.stderr)


def test_a_fresh_home_gets_a_minimal_serve_toml_for_the_git_email(machine):
    home, checkout, run, env = machine
    (home / ".gitconfig").write_text("[user]\n\temail = me+tg@example.com\n")
    done = run(checkout("1.0.0"), USER="someone")
    assert done.returncode == 0, done.stdout + done.stderr
    serve = home / ".taskgraph" / "serve.toml"
    assert serve.read_text() == '[deciders]\noperator = ["me+tg@example.com"]\n' and stat.S_IMODE(serve.stat().st_mode) == 0o600
    assert stat.S_IMODE((home / ".taskgraph").stat().st_mode) == 0o700
    assert f"serve.toml: wrote {serve} (operator me+tg@example.com)" in done.stdout


def test_without_a_git_email_the_login_is_the_user(machine):
    home, checkout, run, env = machine
    done = run(checkout("1.0.0"), USER='a "b"')
    assert done.returncode == 0, done.stdout + done.stderr
    assert (home / ".taskgraph" / "serve.toml").read_text() == '[deciders]\noperator = ["a \\"b\\""]\n'


def test_an_existing_serve_toml_is_never_touched(machine):
    home, checkout, run, env = machine
    (home / ".taskgraph").mkdir()
    serve = home / ".taskgraph" / "serve.toml"
    serve.write_text("# mine\n[serve]\ntrust_localhost = false\n")
    serve.chmod(0o644)
    before = serve.stat().st_mtime_ns
    done = run(checkout("1.0.0"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert serve.read_text() == "# mine\n[serve]\ntrust_localhost = false\n" and serve.stat().st_mtime_ns == before and stat.S_IMODE(serve.stat().st_mode) == 0o644
    assert f"serve.toml: left alone ({serve})" in done.stdout
    again = run(checkout("1.0.1"))
    assert "left alone" in again.stdout
