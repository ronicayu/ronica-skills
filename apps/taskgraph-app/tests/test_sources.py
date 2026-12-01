import json
import os
import stat
import sys

import pytest

from conftest import FAKE_TG, FakeTg
from taskgraph_app.providers import owned_file
from taskgraph_app.sources import Sources, build_env
from taskgraph_app.tgclient import TgClient, TgError


class World:
    def __init__(self, tmp_path, fake, environ=None):
        self.home = tmp_path / "home"
        self.folder = self.home / ".taskgraph"
        self.providers = self.folder / "providers"
        self.providers.mkdir(parents=True)
        self.tmp, self.fake = tmp_path, fake
        self.environ = {"PATH": os.environ["PATH"], "HOME": str(self.home), "FAKE_TG_STATE": str(fake.folder), "TASKGRAPH_APP_TEST_ENV": "FAKE_TG_STATE",
                        "TASKGRAPH_PROVIDERS": str(self.providers), **(environ or {})}
        self.sources = Sources(home=self.home, rescan=0, environ=self.environ)
        self.client = TgClient(lambda: str(FAKE_TG), sys.executable, version_ttl=0, projects_ttl=0, log=lambda text: None)
        self.sources.bind(self.client)
        (self.folder / "tasks.db").write_text("")  # the default store exists
        fake.set(commands={"projects": [{"project": "vmt", "backend": "sqlite"}, {"project": "web-docs", "backend": "sqlite"}]})

    def toml(self, text, name="work/.taskgraph.toml"):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return str(path)

    def register(self, project, config=None, mode=0o600, name=None):
        data = {"version": 1, "project": project, "cwd": str(self.tmp), "sessions": [sys.executable, "x"], "decide": [sys.executable, "y"]}
        if config:
            data["taskgraph_config"] = config
        path = self.providers / f"{name or project}.json"
        path.write_text(json.dumps(data))
        path.chmod(mode)

    def serve(self, text):
        (self.folder / "serve.toml").write_text(text)

    def names(self):
        return {p.name: (p.backend, p.error) for p in self.sources.projects()}


GITHUB = 'version = 1\n[projects."{}"]\nbackend = "github"\nrepo = "o/{}"\n'


@pytest.fixture
def world(tmp_path, fake):
    return World(tmp_path, fake)


def test_the_environment_of_a_default_store_project_turns_discovery_off():
    env = build_env(None, "/db/tasks.db", {"PATH": "/p", "HOME": "/h", "LANG": "C", "TASKGRAPH_TODAY": "2020-01-01", "TASKGRAPH_PROVIDERS": "/x",
                                           "GH_TOKEN": "t", "GITHUB_TOKEN": "g", "TASKGRAPH_DB": "/other", "TASKGRAPH_CONFIG": "/other.toml", "SECRET": "s"})
    assert env == {"PATH": "/p", "HOME": "/h", "LANG": "C", "TASKGRAPH_DB": "/db/tasks.db", "TASKGRAPH_CONFIG": ""}


def test_the_environment_of_a_config_project_has_the_config_and_the_github_variables_only():
    env = build_env("/r/.taskgraph.toml", "/db/tasks.db", {"PATH": "/p", "HOME": "/h", "GH_HOST": "h", "GITHUB_TOKEN": "g", "TASKGRAPH_TODAY": "1", "TASKGRAPH_DB": "/d", "FAKE": "f"})
    assert env == {"PATH": "/p", "HOME": "/h", "TASKGRAPH_CONFIG": "/r/.taskgraph.toml", "GH_HOST": "h", "GITHUB_TOKEN": "g"}


def test_only_the_names_the_test_setting_lists_pass_and_only_when_they_are_well_formed():
    environ = {"PATH": "/p", "FAKE_GH_STATE": "/s", "TASKGRAPH_GH": "gh", "evil": "x", "TASKGRAPH_APP_TEST_ENV": "FAKE_GH_STATE, TASKGRAPH_GH,evil,MISSING,"}
    env = build_env("/c.toml", "/d", environ)
    assert env["FAKE_GH_STATE"] == "/s" and env["TASKGRAPH_GH"] == "gh" and "evil" not in env and "MISSING" not in env
    assert "FAKE_GH_STATE" not in build_env("/c.toml", "/d", {"PATH": "/p", "FAKE_GH_STATE": "/s"})


def test_the_default_store_lists_its_projects_and_a_registration_adds_the_project_of_its_config(world):
    config = world.toml(GITHUB.format("honest-router", "hr"))
    world.register("honest-router", config)
    assert world.names() == {"honest-router": ("github", None), "vmt": ("sqlite", None), "web-docs": ("sqlite", None)}
    assert world.sources.get("honest-router").config == config
    assert world.sources.get("vmt").config is None


def test_serve_toml_sources_are_listed_after_the_registrations_and_the_first_wins_with_one_warning(world, capsys):
    first = world.toml(GITHUB.format("shared", "a"), "a/.taskgraph.toml")
    second = world.toml(GITHUB.format("shared", "b") + GITHUB.format("only-b", "b").split("\n", 1)[1], "b/.taskgraph.toml")
    world.register("shared", first)
    world.serve(f'[[sources]]\nconfig = "{second}"\n')
    for _ in range(3):
        assert world.names()["shared"] == ("github", None) and world.sources.get("shared").config == first
    assert world.names()["only-b"] == ("github", None)
    err = capsys.readouterr().err
    assert err.count("project shared is in") == 1 and first in err and second in err and "the first wins" in err


def test_registrations_come_in_file_name_order(world):
    a, b = world.toml(GITHUB.format("p", "a"), "a/.taskgraph.toml"), world.toml(GITHUB.format("p", "b"), "b/.taskgraph.toml")
    world.register("one", b, name="2-second")
    world.register("two", a, name="1-first")
    assert world.sources.get("p").config == a


def test_a_config_wins_over_the_same_project_in_the_default_store_and_the_switcher_shows_it_once(world, capsys):
    config = world.toml(GITHUB.format("vmt", "vmt"))
    world.register("vmt", config)
    rows = [p for p in world.sources.projects() if p.name == "vmt"]
    assert [(p.backend, p.config) for p in rows] == [("github", config)]
    world.sources.projects()
    assert capsys.readouterr().err.count("the config wins") == 1


def test_a_registration_without_a_config_is_a_project_of_the_default_store(world):
    world.register("brand-new")
    assert world.names()["brand-new"] == ("sqlite", None) and world.sources.registration("brand-new").taskgraph_config is None


@pytest.mark.parametrize("path,error", [
    ("MISSING", "config missing: .taskgraph.toml"),
    ("relative/.taskgraph.toml", "config not an absolute path: .taskgraph.toml"),
])
def test_a_config_that_is_not_usable_lists_the_project_with_an_error_and_never_reads_the_default_store(world, path, error):
    world.register("honest-router", str(world.tmp / "nowhere" / ".taskgraph.toml") if path == "MISSING" else path)
    assert world.names()["honest-router"] == ("github", error)
    assert world.fake.calls("decisions") == []


def test_a_config_that_does_not_parse_or_is_not_a_regular_file_is_an_error(world):
    bad = world.toml("this is not toml [")
    world.register("one", bad)
    folder = world.tmp / "dir.toml"
    folder.mkdir()
    world.register("two", str(folder))
    names = world.names()
    assert names["one"][1].startswith("config cannot be read:") and names["two"][1] == "config not a regular file: dir.toml"


@pytest.mark.parametrize("mode", [0o666, 0o662, 0o626])
def test_a_config_that_group_or_others_can_write_is_not_accepted(world, mode):
    config = world.toml(GITHUB.format("honest-router", "hr"))
    os.chmod(config, mode)
    world.register("honest-router", config)
    assert world.names()["honest-router"] == ("github", "config writable by group or others: .taskgraph.toml")


def test_a_config_that_another_user_owns_is_not_accepted(world, monkeypatch):
    config = world.toml(GITHUB.format("honest-router", "hr"))
    world.register("honest-router", config)
    monkeypatch.setattr(os, "getuid", lambda: os.stat(config).st_uid + 1)
    assert owned_file(config) == "not owned by the user of the app"
    monkeypatch.undo()
    assert owned_file(config) is None and owned_file("rel") == "not an absolute path" and owned_file(config + ".none") == "missing"


def test_a_registration_that_others_can_write_is_skipped_with_one_warning(world, capsys):
    world.register("loose", mode=0o666)
    for _ in range(3):
        assert "loose" not in world.names()
    assert capsys.readouterr().err.count("loose.json: writable by group or others") == 1


def test_a_config_that_does_not_list_the_project_of_its_registration_is_an_error(world):
    config = world.toml(GITHUB.format("other", "o"))
    world.register("honest-router", config)
    assert world.names()["honest-router"] == ("github", "not in .taskgraph.toml") and world.names()["other"] == ("github", None)


def test_listing_config_projects_starts_no_process_and_a_failed_read_marks_the_project(world):
    config = world.toml(GITHUB.format("honest-router", "hr"))
    world.register("honest-router", config)
    for _ in range(3):
        assert world.names()["honest-router"] == ("github", None)
        assert world.sources.get("honest-router") is not None and world.sources.get("nope") is None
    assert {c["project"] for c in world.fake.calls()} == {"taskgraph"}  # only the default store is listed; no tg call for the config project
    world.sources.note("honest-router", "not in its .taskgraph.toml")
    assert world.names()["honest-router"] == ("github", "not in its .taskgraph.toml")
    world.sources.note("honest-router", None)
    assert world.names()["honest-router"] == ("github", None)


def test_an_unreadable_serve_toml_source_is_only_a_warning(world, capsys):
    world.serve('[[sources]]\nconfig = "/nowhere/.taskgraph.toml"\n')
    assert world.names() == {"vmt": ("sqlite", None), "web-docs": ("sqlite", None)}
    assert "/nowhere/.taskgraph.toml: missing" in capsys.readouterr().err


def test_the_files_are_read_again_only_after_the_rescan_time(world):
    sources = Sources(home=world.home, rescan=1000, environ=world.environ)
    sources.bind(world.client)
    sources.scan()
    world.register("late")
    sources.scan()
    assert sources.registration("late") is None
    sources.rescan = 0
    assert sources.registration("late") is not None


def test_settings_come_from_the_app_table(world):
    python = world.home / "bin" / "python3"  # the test's own file: a CI runner's interpreter may fail the owner check
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    world.serve(f'[app]\ntg = "~/bin/tg.py"\npython = "{python}"\ndefault_db = "~/store/tasks.db"\n')
    settings = world.sources.settings()
    assert settings.tg == str(world.home / "bin" / "tg.py") or settings.tg.endswith("/bin/tg.py")
    assert settings.python == str(python) and settings.default_db.endswith("/store/tasks.db")


def test_a_default_store_that_does_not_exist_is_not_listed_and_not_created(world):
    (world.folder / "tasks.db").unlink()
    assert world.names() == {} and world.fake.calls() == []


def test_the_stores_carry_the_environment_of_the_table(world):
    config = world.toml(GITHUB.format("honest-router", "hr"))
    world.register("honest-router", config)
    default, github = world.sources.default_store(), world.sources.store(world.sources.get("honest-router"))
    assert default.environ()["TASKGRAPH_CONFIG"] == "" and default.environ()["TASKGRAPH_DB"].endswith("tasks.db") and default.shared and not default.github
    assert github.environ()["TASKGRAPH_CONFIG"] == config and "TASKGRAPH_DB" not in github.environ() and github.github and not github.shared
    assert github.cwd == os.path.dirname(config)


def test_tg_gets_that_environment_when_it_runs(world):
    config = world.toml(GITHUB.format("honest-router", "hr"))
    world.register("honest-router", config)
    world.sources.projects()
    world.client.version(world.sources.store(world.sources.get("honest-router")), "honest-router")
    seen = {c["project"]: c["env"] for c in world.fake.calls()}
    assert seen["honest-router"]["TASKGRAPH_CONFIG"] == config and "TASKGRAPH_DB" not in seen["honest-router"]
    assert seen["taskgraph"]["TASKGRAPH_CONFIG"] == "" and "FAKE_TG_STATE" in seen["taskgraph"]


def test_a_too_old_tg_raises_for_the_whole_list(world):
    world.fake.update(exit={"projects": 2})
    with pytest.raises(TgError) as caught:
        world.sources.projects()
    assert caught.value.kind == "old"


def test_the_test_setting_refuses_what_is_already_set_and_the_names_that_steer_tg():
    environ = {"PATH": "/p", "HOME": "/h", "TASKGRAPH_DB": "/d", "TASKGRAPH_CONFIG": "/c", "TASKGRAPH_TODAY": "2020-01-01", "TASKGRAPH_PROVIDERS": "/x",
               "TASKGRAPH_APP_TEST_ENV": "PATH,HOME,TASKGRAPH_DB,TASKGRAPH_CONFIG,TASKGRAPH_TODAY,TASKGRAPH_PROVIDERS,TASKGRAPH_APP_TEST_ENV,FAKE_OK"}
    assert build_env(None, "/db", environ) == {"PATH": "/p", "HOME": "/h", "TASKGRAPH_DB": "/db", "TASKGRAPH_CONFIG": ""}
    assert build_env("/c.toml", "/db", {**environ, "FAKE_OK": "1"})["FAKE_OK"] == "1"
    assert build_env("/c.toml", "/db", {**environ, "FAKE_OK": "1"})["TASKGRAPH_CONFIG"] == "/c.toml"


def test_a_config_that_is_a_symlink_or_sits_in_a_folder_others_can_write_is_not_accepted(world):
    real = world.toml(GITHUB.format("honest-router", "hr"), "real/.taskgraph.toml")
    link = world.tmp / "link.toml"
    link.symlink_to(real)
    world.register("one", str(link))
    shared = world.toml(GITHUB.format("two", "t"), "shared/.taskgraph.toml")
    os.chmod(os.path.dirname(shared), 0o777)
    world.register("two", shared)
    names = world.names()
    assert names["one"][1] == "config a symlink: link.toml" and names["two"][1] == "config in a folder that group or others can write: .taskgraph.toml"
    assert owned_file(real) is None


def test_serve_toml_that_others_can_write_is_ignored_with_one_warning(world, capsys):
    world.serve('[app]\ntg = "/x/tg.py"\n[[sources]]\nconfig = "/nowhere/.taskgraph.toml"\n[deciders]\noperator = ["a@b"]\n')
    os.chmod(world.folder / "serve.toml", 0o666)
    for _ in range(3):
        assert world.sources.settings().tg is None
    err = capsys.readouterr().err
    assert err.count("serve.toml: writable by group or others") == 1
    os.chmod(world.folder / "serve.toml", 0o600)
    world.sources.signature = None
    assert world.sources.settings().tg == "/x/tg.py"


def test_a_python_that_others_can_write_or_that_is_missing_is_not_used(world, tmp_path):
    exe = tmp_path / "py"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    world.serve(f'[app]\npython = "{exe}"\n')
    assert world.sources.settings().python == str(exe)
    exe.chmod(0o777)
    world.sources.signature = None
    assert world.sources.settings().python is None
    world.serve('[app]\npython = "relative/python"\n')
    world.sources.signature = None
    assert world.sources.settings().python is None
