import sqlite3
from contextlib import closing, contextmanager


SCHEMA = '''
CREATE TABLE IF NOT EXISTS matches (
    match TEXT PRIMARY KEY,
    parameters TEXT NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('playing', 'closed'))
);
CREATE TABLE IF NOT EXISTS requests (
    request TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    parameters TEXT NOT NULL,
    outcome TEXT
);
CREATE TABLE IF NOT EXISTS departures (
    sequence INTEGER PRIMARY KEY,
    request TEXT NOT NULL UNIQUE REFERENCES requests(request),
    match TEXT NOT NULL REFERENCES matches(match),
    occurrence TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vacancies (
    vacancy TEXT PRIMARY KEY,
    departure TEXT NOT NULL UNIQUE,
    match TEXT NOT NULL REFERENCES matches(match),
    team TEXT NOT NULL,
    active_permit TEXT,
    receipt TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS permits (
    permit TEXT PRIMARY KEY,
    match TEXT NOT NULL REFERENCES matches(match),
    team TEXT NOT NULL,
    vacancy TEXT NOT NULL REFERENCES vacancies(vacancy),
    player TEXT NOT NULL,
    gate TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('issued', 'used', 'stopped')),
    delivered INTEGER NOT NULL DEFAULT 0 CHECK(delivered IN (0, 1))
);
CREATE TABLE IF NOT EXISTS moves (
    request TEXT PRIMARY KEY REFERENCES requests(request),
    original TEXT NOT NULL UNIQUE REFERENCES permits(permit),
    settlement TEXT,
    receiver TEXT UNIQUE REFERENCES permits(permit)
);
CREATE TABLE IF NOT EXISTS confirmed_entries (
    permit TEXT PRIMARY KEY REFERENCES permits(permit),
    receipt TEXT NOT NULL UNIQUE,
    vacancy TEXT NOT NULL UNIQUE REFERENCES vacancies(vacancy),
    match TEXT NOT NULL REFERENCES matches(match),
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_issues (
    permit TEXT NOT NULL REFERENCES permits(permit),
    reason TEXT NOT NULL,
    PRIMARY KEY (permit, reason)
);
CREATE TABLE IF NOT EXISTS books (
    book TEXT PRIMARY KEY,
    match TEXT NOT NULL REFERENCES matches(match),
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS finishes (
    request TEXT PRIMARY KEY REFERENCES requests(request),
    match TEXT NOT NULL UNIQUE REFERENCES matches(match),
    stage TEXT NOT NULL CHECK(stage IN ('pending', 'finished'))
);
CREATE TABLE IF NOT EXISTS finish_gates (
    match TEXT NOT NULL REFERENCES matches(match),
    gate TEXT NOT NULL,
    recorded_ns INTEGER NOT NULL,
    PRIMARY KEY (match, gate)
);
CREATE INDEX IF NOT EXISTS departures_by_match ON departures(match, sequence);
CREATE INDEX IF NOT EXISTS vacancies_by_match ON vacancies(match, team);
CREATE INDEX IF NOT EXISTS permits_by_match ON permits(match);
CREATE INDEX IF NOT EXISTS entries_by_match ON confirmed_entries(match);
'''


def connect_match_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_match_store(path):
    with closing(connect_match_store(path)) as db:
        db.executescript(SCHEMA)


@contextmanager
def match_transaction(db, *, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
