import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from tgstore.cached import EXTRA, open_cache  # noqa: E402
import tgstore.sqlite as store  # noqa: E402
from tgstore.sqlite import BACKUP_SUFFIX, connect, rebuild_tasks  # noqa: E402
from tgstore.base import StoreError  # noqa: E402

# The database as the release before the one that added the status "dropped" created it.
PREVIOUS_SCHEMA = """
CREATE TABLE tasks (
  id INTEGER PRIMARY KEY,
  project TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done')),
  notes TEXT NOT NULL DEFAULT '',
  meta TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  done_at TEXT,
  parent_id INTEGER REFERENCES tasks(id)
);
CREATE TABLE deps (
  task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  depends_on INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  PRIMARY KEY (task_id, depends_on),
  CHECK (task_id <> depends_on)
);
CREATE INDEX idx_tasks_project_status ON tasks(project, status);
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  task_id INTEGER NOT NULL,
  project TEXT NOT NULL,
  at TEXT NOT NULL,
  field TEXT NOT NULL,
  old TEXT,
  new TEXT
);
CREATE INDEX idx_events_at ON events(at);
CREATE TABLE baselines (
  project TEXT NOT NULL,
  label TEXT NOT NULL,
  at TEXT NOT NULL,
  task_id INTEGER NOT NULL,
  title TEXT NOT NULL,
  type TEXT NOT NULL,
  start TEXT,
  due TEXT,
  PRIMARY KEY (project, label, task_id)
);
CREATE TABLE results (
  id INTEGER PRIMARY KEY,
  task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  at TEXT NOT NULL,
  status TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'task',
  attempt INTEGER,
  author TEXT,
  body TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_results_task ON results(task_id, id);
"""
TABLES = ("tasks", "deps", "results", "events", "baselines")


def fill(conn):
    conn.executescript(PREVIOUS_SCHEMA)
    conn.executemany(
        "INSERT INTO tasks (id, project, title, status, notes, meta, created_at, updated_at, done_at, parent_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "demo", "Epic", "open", "why", '{"type": "objective"}', "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", None, None),
            (2, "demo", "Child one", "done", "", '{"owner": "ann"}', "2026-01-01T00:00:00Z", "2026-01-03T00:00:00Z", "2026-01-03T00:00:00Z", 1),
            (3, "demo", "Child two", "in_progress", "n", "{}", "2026-01-01T00:00:00Z", "2026-01-04T00:00:00Z", None, 1),
            (7, "other", "Elsewhere", "open", "", '{"type": "milestone", "date": "2026-02-01"}', "2026-01-05T00:00:00Z", "2026-01-05T00:00:00Z", None, None),
        ],
    )
    conn.executemany("INSERT INTO deps (task_id, depends_on) VALUES (?, ?)", [(3, 2), (3, 7)])
    conn.executemany(
        "INSERT INTO results (id, task_id, at, status, kind, attempt, author, body, summary) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(5, 2, "2026-01-03T00:00:00Z", "done", "task", 1, "ann", "body one", "short"), (9, 3, "2026-01-04T00:00:00Z", "wip", "note", None, None, "body two", "")],
    )
    conn.executemany(
        "INSERT INTO events (id, task_id, project, at, field, old, new) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(1, 2, "demo", "2026-01-03T00:00:00Z", "status", '"open"', '"done"'), (2, 3, "demo", "2026-01-04T00:00:00Z", "status", '"open"', '"in_progress"')],
    )
    conn.execute("INSERT INTO baselines VALUES ('demo', 'v1', '2026-01-06T00:00:00Z', 2, 'Child one', 'task', NULL, '2026-02-01')")
    conn.commit()


def rows(path):
    with closing(sqlite3.connect(path)) as conn:
        # the columns every release since 1.26 has; the nullable results.key of 1.29.0 is checked in test_results_key.py
        names = {t: ", ".join(r[1] for r in conn.execute(f"PRAGMA table_info({t})") if r[1] != "key" or t != "results") for t in TABLES}
        return {t: [tuple(r) for r in conn.execute(f"SELECT {names[t]} FROM {t} ORDER BY 1, 2")] for t in TABLES}


def definition(path):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()[0]


@pytest.fixture
def old_db(tmp_path):
    path = tmp_path / "tasks.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")  # as every database that tg has opened before
        fill(conn)
    return path


def test_the_rebuild_keeps_every_row_and_allows_the_new_status(old_db):
    before = rows(old_db)
    assert "'dropped'" not in definition(old_db)
    with closing(connect(old_db)) as conn:
        assert "'dropped'" in definition(old_db)
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        conn.execute("UPDATE tasks SET status='dropped' WHERE id=3")
        conn.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE tasks SET status='gone' WHERE id=3")
    assert rows(old_db) == before


def test_the_rebuild_keeps_the_indexes_and_the_links_between_tables(old_db):
    with closing(connect(old_db)) as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='tasks'")}
        assert "idx_tasks_project_status" in names
        conn.execute("DELETE FROM tasks WHERE id=2")
        conn.commit()
        assert [r[0] for r in conn.execute("SELECT task_id FROM results")] == [3]
        assert [tuple(r) for r in conn.execute("SELECT task_id, depends_on FROM deps")] == [(3, 7)]
        assert conn.execute("SELECT parent_id FROM tasks WHERE id=3").fetchone()[0] == 1


def test_the_rebuild_recreates_an_index_and_a_trigger_of_the_table(old_db):
    with closing(sqlite3.connect(old_db)) as conn:
        conn.execute("CREATE INDEX idx_extra ON tasks(title)")
        conn.execute("CREATE TRIGGER touch AFTER UPDATE OF notes ON tasks BEGIN UPDATE tasks SET updated_at='t' WHERE id=NEW.id; END")
        conn.commit()
    with closing(connect(old_db)) as conn:
        kept = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE tbl_name='tasks' AND type IN ('index', 'trigger')")}
    assert {"idx_extra", "touch", "idx_tasks_project_status"} <= kept


def test_a_copy_of_the_old_database_is_kept(old_db):
    before = rows(old_db)
    with closing(connect(old_db)):
        pass
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    assert backup.exists() and rows(backup) == before and "'dropped'" not in definition(backup)
    assert not list(old_db.parent.glob("*.tmp-*"))


def test_a_second_open_changes_nothing(old_db):
    with closing(connect(old_db)):
        pass
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    first = (definition(old_db), rows(old_db), backup.read_bytes())
    with closing(connect(old_db)) as conn:
        conn.execute("UPDATE tasks SET title='changed' WHERE id=1")
        conn.commit()
    with closing(connect(old_db)):
        pass
    assert definition(old_db) == first[0] and backup.read_bytes() == first[2]
    assert [r for r in rows(old_db)["tasks"] if r[0] == 1][0][2] == "changed"


def test_a_new_database_needs_neither_a_rebuild_nor_a_copy(tmp_path):
    path = tmp_path / "fresh.db"
    with closing(connect(path)):
        pass
    assert "'dropped'" in definition(path) and not Path(str(path) + BACKUP_SUFFIX).exists()


def test_an_existing_copy_is_not_overwritten(old_db):
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    backup.write_bytes(b"an earlier copy")
    with closing(connect(old_db)):
        pass
    assert backup.read_bytes() == b"an earlier copy" and "'dropped'" in definition(old_db)


def test_a_database_with_a_link_to_a_missing_task_still_opens(old_db):
    with closing(sqlite3.connect(old_db)) as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("INSERT INTO deps (task_id, depends_on) VALUES (3, 99)")
        conn.commit()
    before = rows(old_db)
    with closing(connect(old_db)):
        pass
    assert rows(old_db) == before and "'dropped'" in definition(old_db)


def test_a_process_that_lost_the_race_finds_the_new_table_and_does_nothing(old_db):
    class Stale:
        """A connection whose first look at the table definition is from before another process rebuilt it."""

        def __init__(self, conn, sql):
            self.conn, self.sql = conn, sql

        def execute(self, sql, *args):
            if self.sql and "name='tasks'" in sql and "type='table'" in sql:
                sql, self.sql = "SELECT ?", None
                return self.conn.execute(sql, (self.old,))
            return self.conn.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    old_sql = definition(old_db)
    with closing(connect(old_db)):
        pass
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    kept = (rows(old_db), backup.read_bytes())
    with closing(sqlite3.connect(old_db)) as conn:
        stale = Stale(conn, True)
        stale.old = old_sql
        rebuild_tasks(stale)
    assert (rows(old_db), backup.read_bytes()) == kept and "'dropped'" in definition(old_db)


def test_processes_that_open_an_old_database_together_all_succeed(old_db):
    before = rows(old_db)
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); from contextlib import closing; from tgstore.sqlite import connect\n"
        "with closing(connect(sys.argv[2])) as conn: conn.execute('SELECT 1').fetchone()\n"
    )
    procs = [subprocess.Popen([sys.executable, "-I", "-c", code, str(SCRIPTS), str(old_db)], stderr=subprocess.PIPE, text=True) for _ in range(6)]
    for p in procs:
        assert p.wait(timeout=60) == 0, p.stderr.read()
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    assert rows(old_db) == before and rows(backup) == before
    assert "'dropped'" in definition(old_db) and "'dropped'" not in definition(backup)
    with closing(sqlite3.connect(old_db)) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert not list(old_db.parent.glob("*.tmp-*"))


def test_the_github_cache_is_rebuilt_without_losing_what_hangs_on_its_tasks(tmp_path):
    path = tmp_path / "cache.db"
    with closing(sqlite3.connect(path)) as conn:
        fill(conn)
        conn.executescript(EXTRA)
        conn.execute("INSERT INTO remote_tasks (task_id, node_id, db_id, meta, fingerprint) VALUES (2, 'N2', 22, '{}', 'f')")
        conn.execute("INSERT INTO local_meta (task_id, key, value) VALUES (2, 'k', 'v')")
        conn.commit()
    before = rows(path)
    with closing(open_cache(path)) as conn:
        assert "'dropped'" in definition(path)
        assert [tuple(r) for r in conn.execute("SELECT task_id, node_id, db_id FROM remote_tasks")] == [(2, "N2", 22)]
        assert [tuple(r) for r in conn.execute("SELECT task_id, key, value FROM local_meta")] == [(2, "k", "v")]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert rows(path) == before
    assert not Path(str(path) + BACKUP_SUFFIX).exists()  # a cache can be pulled again


def test_a_view_and_a_trigger_of_the_user_do_not_stop_the_rebuild(old_db):
    with closing(sqlite3.connect(old_db)) as conn:
        conn.execute("CREATE VIEW v_open AS SELECT id FROM tasks WHERE status='open'")
        conn.execute("CREATE TABLE audit (n INTEGER)")
        conn.execute("CREATE TRIGGER on_dep AFTER INSERT ON audit BEGIN UPDATE tasks SET notes='seen' WHERE id=1; END")
        conn.commit()
    with closing(connect(old_db)) as conn:
        assert "'dropped'" in definition(old_db)
        assert [r[0] for r in conn.execute("SELECT id FROM v_open ORDER BY id")] == [1, 7]
        conn.execute("INSERT INTO audit VALUES (1)")
        assert conn.execute("SELECT notes FROM tasks WHERE id=1").fetchone()[0] == "seen"
        assert conn.execute("PRAGMA legacy_alter_table").fetchone()[0] == 0


def read_only_folder(old_db, monkeypatch, tmp_path):
    home = tmp_path.parent / (tmp_path.name + "-home")
    monkeypatch.setenv("HOME", str(home))
    keep = sqlite3.connect(old_db)  # keeps the -wal and -shm files in place, so the database opens in a folder that cannot be written
    keep.execute("SELECT 1").fetchall()
    os.chmod(old_db.parent, 0o555)
    return home, keep


def skip_unless_usable_in_a_read_only_folder(db):
    """Some systems cannot use a WAL database in a folder they cannot write at all; there the backup question never comes up."""
    try:
        with closing(sqlite3.connect(db)) as probe:
            probe.execute("PRAGMA journal_mode=WAL")
            probe.execute("BEGIN IMMEDIATE")
            probe.rollback()
    except sqlite3.OperationalError as e:
        os.chmod(db.parent, 0o755)
        pytest.skip(f"this system cannot write a WAL database in a read-only folder: {e}")


def test_a_folder_that_cannot_be_written_gets_its_copy_in_the_home_folder(old_db, tmp_path, monkeypatch):
    before = rows(old_db)
    home, keep = read_only_folder(old_db, monkeypatch, tmp_path)
    try:
        skip_unless_usable_in_a_read_only_folder(old_db)
        with closing(connect(old_db)):
            pass
    finally:
        os.chmod(old_db.parent, 0o755)
        keep.close()
    copy = home / ".taskgraph" / "backups" / ("tasks.db" + BACKUP_SUFFIX)
    assert rows(copy) == before and "'dropped'" not in definition(copy) and "'dropped'" in definition(old_db)
    assert not list(copy.parent.glob("*.tmp-*"))


def test_without_any_place_for_a_copy_the_upgrade_stops_and_says_how_to_go_on(old_db, tmp_path, monkeypatch):
    before = rows(old_db)
    blocked = tmp_path.parent / (tmp_path.name + "-blocked")
    monkeypatch.setenv("HOME", str(blocked))
    blocked.write_text("a file where the folder should be")
    keep = sqlite3.connect(old_db)
    keep.execute("SELECT 1").fetchall()
    os.chmod(old_db.parent, 0o555)
    try:
        skip_unless_usable_in_a_read_only_folder(old_db)
        with pytest.raises(StoreError) as e:
            connect(old_db)
        assert str(old_db) + BACKUP_SUFFIX in str(e.value) and str(blocked / ".taskgraph" / "backups") in str(e.value)
        assert "TASKGRAPH_MIGRATE_WITHOUT_BACKUP=1" in str(e.value)
        assert "'dropped'" not in definition(old_db) and rows(old_db) == before
        monkeypatch.setenv("TASKGRAPH_MIGRATE_WITHOUT_BACKUP", "1")
        with closing(connect(old_db)):
            pass
        assert "'dropped'" in definition(old_db) and rows(old_db) == before
    finally:
        os.chmod(old_db.parent, 0o755)
        keep.close()


def test_the_copy_is_taken_again_when_another_process_wrote_after_it(old_db, monkeypatch):
    real = store.keep_backup
    calls = []

    def writing_in_between(conn, made=None):
        result = real(conn, made)
        calls.append(made)
        if len(calls) == 1:
            with closing(sqlite3.connect(old_db)) as other:
                other.execute("INSERT INTO tasks (id, project, title, created_at, updated_at) VALUES (50, 'demo', 'late', 't', 't')")
                other.commit()
        return result

    monkeypatch.setattr(store, "keep_backup", writing_in_between)
    with closing(connect(old_db)):
        pass
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    assert len(calls) == 2 and rows(backup) == rows(old_db)
    assert [r for r in rows(backup)["tasks"] if r[0] == 50] and "'dropped'" not in definition(backup)


def test_a_copy_that_was_there_before_is_left_alone_when_the_database_changes(old_db, monkeypatch):
    backup = Path(str(old_db) + BACKUP_SUFFIX)
    backup.write_bytes(b"an earlier copy")
    real = store.data_version
    seen = []

    def moving(conn):
        seen.append(1)
        return real(conn) + len(seen)

    monkeypatch.setattr(store, "data_version", moving)
    with closing(connect(old_db)):
        pass
    assert backup.read_bytes() == b"an earlier copy" and "'dropped'" in definition(old_db)


def test_a_temporary_copy_of_a_dead_process_is_removed_and_one_of_a_live_process_stays(old_db):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    backup = str(old_db) + BACKUP_SUFFIX
    gone, live = Path(f"{backup}.tmp-{dead.pid}"), Path(f"{backup}.tmp-{os.getppid()}")
    gone.write_bytes(b"x")
    live.write_bytes(b"y")
    with closing(connect(old_db)):
        pass
    assert not gone.exists() and live.read_bytes() == b"y"
    assert Path(backup).exists()
