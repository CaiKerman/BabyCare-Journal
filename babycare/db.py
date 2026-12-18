"""Private SQLite store; no defaults containing real user data."""
import hashlib
import json
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS households(
 id TEXT PRIMARY KEY, name TEXT NOT NULL, timezone TEXT NOT NULL,
 weather_location TEXT NOT NULL DEFAULT '', night_start TEXT NOT NULL DEFAULT '19:00',
 night_end TEXT NOT NULL DEFAULT '07:00', version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS children(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL UNIQUE REFERENCES households(id),
 display_name TEXT NOT NULL, birth_date TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS users(
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
 display_name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memberships(
 household_id TEXT NOT NULL REFERENCES households(id), user_id TEXT NOT NULL REFERENCES users(id),
 role TEXT NOT NULL CHECK(role IN ('admin','caregiver','viewer')),
 active INTEGER NOT NULL DEFAULT 1, edit_own INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(household_id,user_id));
CREATE TABLE IF NOT EXISTS sessions(
 token_hash TEXT PRIMARY KEY, household_id TEXT NOT NULL, user_id TEXT NOT NULL, csrf TEXT NOT NULL,
 expires_at TEXT NOT NULL,
 FOREIGN KEY(household_id,user_id) REFERENCES memberships(household_id,user_id));
CREATE TABLE IF NOT EXISTS preferences(
 household_id TEXT NOT NULL, user_id TEXT NOT NULL, data TEXT NOT NULL,
 FOREIGN KEY(household_id,user_id) REFERENCES memberships(household_id,user_id),
 PRIMARY KEY(household_id,user_id));
CREATE TABLE IF NOT EXISTS events(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id), actor_id TEXT NOT NULL REFERENCES users(id),
 event_type TEXT NOT NULL, occurred_at TEXT NOT NULL, occurred_timezone TEXT NOT NULL,
 recorded_at TEXT NOT NULL, payload TEXT NOT NULL, schema_version INTEGER NOT NULL DEFAULT 1,
 source TEXT NOT NULL DEFAULT 'button', client_key TEXT NOT NULL, request_hash TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, deleted_at TEXT,
 UNIQUE(household_id,client_key));
CREATE INDEX IF NOT EXISTS event_timeline ON events(household_id,child_id,occurred_at);
CREATE TABLE IF NOT EXISTS event_revisions(
 event_id TEXT NOT NULL REFERENCES events(id), revision INTEGER NOT NULL,
 changed_by TEXT NOT NULL REFERENCES users(id), changed_at TEXT NOT NULL,
 operation TEXT NOT NULL, snapshot TEXT NOT NULL, PRIMARY KEY(event_id,revision));
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY AUTOINCREMENT, household_id TEXT NOT NULL, actor_id TEXT NOT NULL,
 action TEXT NOT NULL, resource_id TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS illness_episodes(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id), label TEXT NOT NULL DEFAULT '',
 start_at TEXT NOT NULL, end_at TEXT, status TEXT NOT NULL CHECK(status IN ('active','recovered')),
 revision INTEGER NOT NULL DEFAULT 1, client_key TEXT NOT NULL,
 created_by TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
 updated_by TEXT NOT NULL REFERENCES users(id), updated_at TEXT NOT NULL,
 UNIQUE(household_id,client_key));
CREATE INDEX IF NOT EXISTS illness_current ON illness_episodes(household_id,child_id,status,start_at);
CREATE TABLE IF NOT EXISTS health_modes(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id), type TEXT NOT NULL CHECK(type IN ('unwell')),
 start_at TEXT NOT NULL, end_at TEXT, reason TEXT NOT NULL DEFAULT '',
 approved_by TEXT NOT NULL REFERENCES users(id), revision INTEGER NOT NULL DEFAULT 1,
 client_key TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(household_id,client_key));
CREATE TABLE IF NOT EXISTS reminder_rules(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id), type TEXT NOT NULL CHECK(type IN ('supplement')),
 title TEXT NOT NULL, dose REAL NOT NULL CHECK(dose>0), unit TEXT NOT NULL,
 time_local TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
 version INTEGER NOT NULL DEFAULT 1, client_key TEXT NOT NULL,
 created_by TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
 updated_by TEXT NOT NULL REFERENCES users(id), updated_at TEXT NOT NULL,
 UNIQUE(household_id,client_key));
CREATE TABLE IF NOT EXISTS reminder_jobs(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id), rule_id TEXT NOT NULL REFERENCES reminder_rules(id),
 rule_version INTEGER NOT NULL, due_at TEXT NOT NULL, period_key TEXT NOT NULL,
 dedup_key TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN
 ('pending','acked','snoozed','skipped','cancelled','expired','failed')),
 attempts INTEGER NOT NULL DEFAULT 0, generation INTEGER NOT NULL DEFAULT 1,
 cancellation_reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(household_id,dedup_key));
CREATE INDEX IF NOT EXISTS reminder_job_due ON reminder_jobs(household_id,child_id,state,due_at);
CREATE TABLE IF NOT EXISTS supplement_intakes(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id), plan_id TEXT NOT NULL REFERENCES reminder_rules(id),
 period_key TEXT NOT NULL, amount REAL NOT NULL, unit TEXT NOT NULL,
 event_id TEXT NOT NULL REFERENCES events(id), recorded_by TEXT NOT NULL REFERENCES users(id),
 recorded_at TEXT NOT NULL, UNIQUE(household_id,plan_id,period_key));
CREATE TABLE IF NOT EXISTS care_handoffs(
 id TEXT PRIMARY KEY, household_id TEXT NOT NULL REFERENCES households(id),
 child_id TEXT NOT NULL REFERENCES children(id),
 from_user_id TEXT NOT NULL REFERENCES users(id), to_user_id TEXT NOT NULL REFERENCES users(id),
 note TEXT NOT NULL DEFAULT '', started_at TEXT NOT NULL, ended_at TEXT,
 revision INTEGER NOT NULL DEFAULT 1, confirmed_by TEXT REFERENCES users(id), confirmed_at TEXT,
 client_key TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
 UNIQUE(household_id,client_key));
CREATE INDEX IF NOT EXISTS handoff_current ON care_handoffs(household_id,child_id,ended_at,started_at);
"""

def uid():
    return str(uuid.uuid4())

def now():
    return datetime.now(UTC)

def iso(dt):
    return dt.astimezone(UTC).isoformat(timespec="microseconds")

def stamp():
    return iso(now())

def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def password_hash(password):
    salt = secrets.token_hex(16)
    raw = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return salt + ":" + raw.hex()

def password_ok(password, stored):
    try:
        salt, expected = stored.split(":")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return secrets.compare_digest(actual.hex(), expected)
    except (ValueError, TypeError):
        return False

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.path.exists():
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            except FileExistsError:
                pass
        c = sqlite3.connect(self.path, timeout=8)
        try:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3):
                raise RuntimeError("数据库版本不受支持；请使用匹配版本及备份。")
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            c.execute("PRAGMA user_version=3")
            c.commit()
        finally:
            c.close()

    @contextmanager
    def connect(self, write=False):
        c = sqlite3.connect(self.path, timeout=8)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=8000")
        try:
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

def audit(c, household, actor, action, resource):
    c.execute("INSERT INTO audit(household_id,actor_id,action,resource_id,created_at) VALUES(?,?,?,?,?)",
              (household, actor, action, resource, stamp()))

def create_household(store, name, timezone, child, birth_date, username, password, display_name):
    h,u,k = uid(),uid(),uid()
    with store.connect(write=True) as c:
        c.execute("INSERT INTO households(id,name,timezone) VALUES(?,?,?)", (h,name,timezone))
        c.execute("INSERT INTO children(id,household_id,display_name,birth_date) VALUES(?,?,?,?)", (k,h,child,birth_date))
        c.execute("INSERT INTO users VALUES(?,?,?,?)", (u,username,password_hash(password),display_name))
        c.execute("INSERT INTO memberships(household_id,user_id,role) VALUES(?,?,?)", (h,u,"admin"))
        audit(c,h,u,"household_created",h)
    return h

def create_account(store, household, username, password, display_name, role):
    u=uid()
    with store.connect(write=True) as c:
        c.execute("INSERT INTO users VALUES(?,?,?,?)", (u,username,password_hash(password),display_name))
        c.execute("INSERT INTO memberships(household_id,user_id,role) VALUES(?,?,?)", (household,u,role))
        audit(c,household,u,"account_created",u)
    return u
