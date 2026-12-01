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
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "TASKGRAPH_APP_PYTHON": sys.executable, "TASKGRAPH_TG": str(FAKE_TG)}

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
    assert plist["EnvironmentVariables"]["PATH"] == "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" and plist["EnvironmentVariables"]["LANG"] == "en_US.UTF-8"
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
