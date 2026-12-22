import hashlib
import os
import sqlite3
from contextlib import closing, contextmanager, suppress
from glob import escape as glob_escape
from pathlib import Path

from tgstore.base import Capabilities, StoreError, check_key, now
from tgstore.changes import changeset, event_rows

DB_TIMEOUT = 30  # seconds a writer waits for the lock; background agents add results concurrently

TASKS_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY,
  project TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done','dropped')),
  notes TEXT NOT NULL DEFAULT '',
  meta TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta)),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  done_at TEXT,
  parent_id INTEGER REFERENCES tasks(id)
);
"""
SCHEMA = TASKS_TABLE + """
CREATE TABLE IF NOT EXISTS deps (
  task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  depends_on INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  PRIMARY KEY (task_id, depends_on),
  CHECK (task_id <> depends_on)
);
CREATE INDEX IF NOT EXISTS idx_tasks_project_status ON tasks(project, status);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  task_id INTEGER NOT NULL,
  project TEXT NOT NULL,
  at TEXT NOT NULL,
  field TEXT NOT NULL,
  old TEXT,
  new TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_at ON events(at);
CREATE TABLE IF NOT EXISTS baselines (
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
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY,
  task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  at TEXT NOT NULL,
  status TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'task',
  attempt INTEGER,
  author TEXT,
  body TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  key TEXT
);
CREATE INDEX IF NOT EXISTS idx_results_task ON results(task_id, id);
"""


def add_column(conn, table, column, definition):
    # Two processes may open an old database at once; the one that loses the race finds the column there.
    if column in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
        return
    try:
        with conn:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except sqlite3.OperationalError as e:
        if "duplicate column name" not in str(e):
            raise


BACKUP_SUFFIX = ".bak-1.28.0"
BACKUP_TRIES = 5  # a rebuild retakes its copy when another process wrote since the copy began
SKIP_BACKUP = "TASKGRAPH_MIGRATE_WITHOUT_BACKUP"


def tasks_definition(conn):
    return conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()[0]


def backup_targets(source):
    name = Path(source).name + BACKUP_SUFFIX
    return [Path(source + BACKUP_SUFFIX), Path.home() / ".taskgraph" / "backups" / name]


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def remove_dead_temps(target):
    for stale in target.parent.glob(glob_escape(target.name) + ".tmp-*"):
        suffix = stale.name.rsplit(".tmp-", 1)[1]
        if suffix.isdigit() and int(suffix) != os.getpid() and not pid_alive(int(suffix)):
            stale.unlink(missing_ok=True)


def keep_backup(conn, made=None):
    """Copy the database before the rebuild. A copy that exists already stays, because it may be newer than the rebuild.
    `made` is the copy this process took on an earlier try; it is replaced. Returns the copy this process holds, or None."""
    source = db_path(conn)
    if not source or os.environ.get(SKIP_BACKUP) == "1":
        return None
    targets = backup_targets(source)
    if made is None and any(t.exists() for t in targets):
        return None
    errors = []
    for target in [made] if made else targets:
        temp = Path(f"{target}.tmp-{os.getpid()}")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            remove_dead_temps(target)
            with closing(sqlite3.connect(temp)) as copy:
                conn.backup(copy)
            if made:
                os.replace(temp, target)
            else:
                os.link(temp, target)
            return target
        except FileExistsError:
            return None
        except (OSError, sqlite3.Error) as e:
            errors.append(f"{target}: {getattr(e, 'strerror', None) or e}")
        finally:
            with suppress(OSError):
                temp.unlink(missing_ok=True)
    raise StoreError(
        f"cannot back up the database {source} before upgrading it ({'; '.join(errors)}). Tried {' and '.join(map(str, targets))}. "
        f"Make one of these folders writable, or set {SKIP_BACKUP}=1 to upgrade without a backup."
    )


def rebuild_tasks(conn, backup=True, after=None):
    """SQLite cannot change a CHECK in place: build the table again, in one transaction with foreign keys off.
    `after(conn)` runs in the same transaction, when the rebuild happened."""
    if "'dropped'" in tasks_definition(conn):
        return
    made = None
    for _ in range(BACKUP_TRIES):
        seen = data_version(conn)
        if backup:
            made = keep_backup(conn, made)
        if rebuild_once(conn, after, seen if made else None):
            return
    raise StoreError("cannot upgrade the database: other processes keep writing to it. Try again when it is quiet.")


def rebuild_once(conn, after, seen):
    """False: the database changed since the copy was taken (`seen` is its version then), nothing was done."""
    columns = ", ".join(r[1] for r in conn.execute("PRAGMA table_info(tasks)"))
    legacy = conn.execute("PRAGMA legacy_alter_table").fetchone()[0]
    conn.execute("PRAGMA foreign_keys=OFF")  # it cannot change inside a transaction
    conn.execute("PRAGMA legacy_alter_table=ON")  # a view or trigger of the user that names tasks must not stop the rename
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if "'dropped'" in tasks_definition(conn):  # another process rebuilt it while this one waited for the lock
                conn.rollback()
                return True
            if seen is not None and data_version(conn) != seen:
                conn.rollback()
                return False
            extras = [r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='tasks' AND type IN ('index', 'trigger') AND sql IS NOT NULL")]
            broken = sorted(map(tuple, conn.execute("PRAGMA foreign_key_check")))
            conn.execute(TASKS_TABLE.replace("IF NOT EXISTS tasks", "tasks_new"))
            conn.execute(f"INSERT INTO tasks_new ({columns}) SELECT {columns} FROM tasks")
            conn.execute("DROP TABLE tasks")
            conn.execute("ALTER TABLE tasks_new RENAME TO tasks")
            for sql in extras:
                conn.execute(sql)
            if sorted(map(tuple, conn.execute("PRAGMA foreign_key_check"))) != broken:
                raise StoreError("the upgrade of the tasks table broke a foreign key; the database is unchanged")
            if after:
                after(conn)
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise
    finally:
        conn.execute(f"PRAGMA legacy_alter_table={'ON' if legacy else 'OFF'}")
        conn.execute("PRAGMA foreign_keys=ON")


def migrate(conn, backup=True, after_rebuild=None):
    add_column(conn, "tasks", "parent_id", "INTEGER REFERENCES tasks(id)")
    add_column(conn, "results", "summary", "TEXT NOT NULL DEFAULT ''")
    add_column(conn, "results", "key", "TEXT")
    with conn:
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_results_key ON results(task_id, key) WHERE key IS NOT NULL")
    rebuild_tasks(conn, backup, after_rebuild)


def connect(path):
    path = Path(path or os.environ.get("TASKGRAPH_DB") or Path.home() / ".taskgraph" / "tasks.db")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise StoreError(f"cannot create the folder of the database {path}: {e.strerror or e}")
    conn = sqlite3.connect(path, timeout=DB_TIMEOUT)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    migrate(conn)
    return conn


def next_id(conn):
    sql = "SELECT MAX(i) FROM (SELECT MAX(id) AS i FROM tasks UNION ALL SELECT MAX(task_id) FROM events UNION ALL SELECT MAX(task_id) FROM baselines)"
    return (conn.execute(sql).fetchone()[0] or 0) + 1


def data_version(conn):
    return conn.execute("PRAGMA data_version").fetchone()[0]


def change_digest(conn, extra=()):
    """A hash of everything `graph-data` and `decisions` read from the store, taken in one read transaction. `extra` names tables that only a
    cache has; their rows are hashed whole. It never calls load(): a few aggregates, and one pass over the task, dependency and decision rows."""
    queries = [
        "SELECT COUNT(*), MAX(id) FROM events",
        "SELECT COUNT(*), MAX(id) FROM results",
        "SELECT id, task_id, at, status, author, summary, body FROM results WHERE kind = 'decision'",
        "SELECT id, project, title, status, notes, meta, created_at, done_at, parent_id FROM tasks",
        "SELECT task_id, depends_on FROM deps",
        "SELECT project, label, at, task_id, title, type, start, due FROM baselines",
        *(f"SELECT * FROM {table}" for table in extra),
    ]
    digest = hashlib.sha256()
    began = not conn.in_transaction
    if began:
        conn.execute("BEGIN")
    try:
        for sql in queries:
            for row in sorted(repr(tuple(r)) for r in conn.execute(sql)):
                digest.update(row.encode("utf-8"))
            digest.update(b"\x00")
    finally:
        if began:
            conn.rollback()
    return digest.hexdigest()


@contextmanager
def joined(conn, immediate=False):
    """A transaction for the block, or the transaction the caller has open."""
    if conn.in_transaction:
        yield
        return
    with conn:
        if immediate:
            conn.execute("BEGIN IMMEDIATE")
        yield


def db_path(conn):
    return conn.execute("PRAGMA database_list").fetchone()[2]


@contextmanager
def record(conn, load):
    before = load(conn)
    yield
    rows = event_rows(changeset(before, load(conn)), now())
    conn.executemany("INSERT INTO events (task_id, project, at, field, old, new) VALUES (?, ?, ?, ?, ?, ?)", rows)


class SqliteStore:
    name = "sqlite"
    caps = Capabilities(
        cross_project_deps=True, claim=False, history="full", baselines="local", soft_delete=False,
        max_blockers=None, max_depth=None, max_children=None,
    )

    def __init__(self, db=None, load=None):
        self.db = db
        self.load = load  # the model reader of tg.py; the event journal compares two loads
        self.resolved = None
        self.before = None  # tasks as they were when the write began; only a remote store keeps it

    def connect(self, *, fresh=False, mode="read", stale_ok=False):
        conn = connect(self.db)
        self.resolved = db_path(conn)
        return conn

    @contextmanager
    def write(self, conn, *, journal=True):
        with conn:
            conn.execute("BEGIN IMMEDIATE")  # take the lock before any read: the journal's before-snapshot and the command's own reads are inside it
            if journal:
                with record(conn, self.load):
                    yield
            else:
                yield

    def new_id(self, conn):
        return next_id(conn)

    def resolve_id(self, provisional):
        return provisional

    def add_result(self, conn, task_id, row):
        # One statement: it checks the task and inserts in the same transaction, and reads nothing it later writes.
        # Inside a write of the caller (tg apply) the row joins that transaction.
        # With a key, the unique index on (task_id, key) decides a race: the loser's insert fails and it returns the winner's row.
        key = check_key(row.key)
        with joined(conn):
            try:
                cur = conn.execute(
                    "INSERT INTO results (task_id, at, status, kind, attempt, author, body, summary, key) SELECT id, ?, ?, ?, ?, ?, ?, ?, ? FROM tasks WHERE id=?",
                    (now(), row.status, row.kind, row.attempt, row.author, row.body, row.summary, key, task_id),
                )
            except sqlite3.IntegrityError:
                if key is None:
                    raise
                found = conn.execute("SELECT * FROM results WHERE task_id=? AND key=?", (task_id, key)).fetchone()
                if found is None:
                    raise
                return {**dict(found), "existing": True}
            if cur.rowcount == 0:
                raise StoreError(f"no such task: {task_id}")
            out = dict(conn.execute("SELECT * FROM results WHERE id=?", (cur.lastrowid,)).fetchone())
            return {**out, "existing": False} if key else out

    def claim(self, conn, task_id):
        pass

    def restate(self, conn, task_id):
        pass

    def claimant_of(self, conn, task_id):
        return None

    def sync(self, *, full=False):
        raise StoreError("tg sync: this project uses the local store; nothing to sync")

    def version(self, conn):
        return data_version(conn)

    def digest(self, conn):
        return change_digest(conn)

    def status(self, conn):
        return {"backend": self.name, "stale": False, "error": None, "refreshed_at": None}

    def path(self):
        if self.resolved is None:
            with closing(self.connect()) as conn:
                return db_path(conn)
        return self.resolved
