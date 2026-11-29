import sqlite3
from contextlib import contextmanager

from wire import Problem


SCHEMA = '''
CREATE TABLE IF NOT EXISTS identity (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    gate TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS permits (
    permit TEXT PRIMARY KEY,
    match TEXT NOT NULL,
    team TEXT NOT NULL,
    vacancy TEXT NOT NULL,
    player TEXT NOT NULL,
    gate TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('active', 'used', 'stopped'))
);
CREATE TABLE IF NOT EXISTS entries (
    sequence INTEGER PRIMARY KEY,
    permit TEXT NOT NULL UNIQUE REFERENCES permits(permit),
    recorded_ns INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admit_requests (
    request TEXT PRIMARY KEY,
    permit TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS closed_matches (
    match TEXT PRIMARY KEY,
    recorded_ns INTEGER NOT NULL
);
'''


def connect_gate_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def gate_transaction(db, *, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def register_gate_identity(db, gate):
    db.executescript(SCHEMA)
    with gate_transaction(db):
        previous = db.execute('SELECT gate FROM identity WHERE singleton = 1').fetchone()
        if previous is None:
            db.execute('INSERT INTO identity VALUES (1, ?)', (gate,))
        elif previous['gate'] != gate:
            raise Problem(409, 'gate_store_identity_conflict')
