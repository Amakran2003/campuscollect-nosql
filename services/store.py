"""Transactions locales : document JSON, outbox et inbox dans la meme base."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path, service):
        self.path, self.service = str(path), service
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    kind TEXT, id TEXT, body TEXT NOT NULL, PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS outbox (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, sent_at TEXT);
                CREATE TABLE IF NOT EXISTS inbox (
                    event_id TEXT PRIMARY KEY, processed_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS dead_letters (
                    message_id TEXT PRIMARY KEY, payload TEXT, reason TEXT, created_at TEXT);
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def transaction(self):
        db = self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def get(db, kind, identifier):
        row = db.execute("SELECT body FROM documents WHERE kind=? AND id=?",
                         (kind, identifier)).fetchone()
        return json.loads(row["body"]) if row else None

    @staticmethod
    def put(db, kind, identifier, body):
        db.execute("INSERT INTO documents VALUES (?,?,?) ON CONFLICT(kind,id) "
                   "DO UPDATE SET body=excluded.body", (kind, identifier, json.dumps(body)))

    @staticmethod
    def all(db, kind):
        return [json.loads(r["body"]) for r in db.execute(
            "SELECT body FROM documents WHERE kind=? ORDER BY id", (kind,))]

    def emit(self, db, name, aggregate_id, data, receivers):
        event = dict(eventId=str(uuid.uuid4()), eventVersion=1, type=name,
                     serviceEmetteur=self.service, serviceRecepteurs=receivers,
                     agregatId=aggregate_id, occurredAt=now(), data=data)
        db.execute("INSERT INTO outbox(event_id,payload) VALUES (?,?)",
                   (event["eventId"], json.dumps(event)))
        return event

    def consume(self, event, handler, after_effect=None):
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM inbox WHERE event_id=?",
                          (event["eventId"],)).fetchone():
                return False
            handler(db, event)
            if after_effect:
                after_effect()
            db.execute("INSERT INTO inbox VALUES (?,?)", (event["eventId"], now()))
        return True
