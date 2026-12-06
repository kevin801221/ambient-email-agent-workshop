"""Local Gmail triage state. This module has no network or mail actions."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DEFAULT_STATE_DIR = ROOT / "data"
RULES_VERSION = "gmail-triage-v1"
TZ = ZoneInfo("Asia/Taipei")
LABELS = {
    "today": "郵件助理/今天處理",
    "reply": "郵件助理/需回覆",
    "waiting": "郵件助理/等待對方",
    "reference": "郵件助理/參考",
    "human": "郵件助理/人工確認",
}
RESULTS = ("classified", "needs_review", "drafted", "existing_draft", "reconcile")
SCHEMA = """
CREATE TABLE IF NOT EXISTS checkpoint (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    upper INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS triage (
    source_id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    initial_category TEXT NOT NULL,
    category TEXT NOT NULL,
    result TEXT NOT NULL,
    safe_summary TEXT,
    is_fixture INTEGER NOT NULL,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
    source_id TEXT NOT NULL REFERENCES triage(source_id),
    observed_at INTEGER NOT NULL,
    previous_category TEXT NOT NULL,
    category TEXT NOT NULL,
    UNIQUE (source_id, observed_at, category)
);
"""


def write(result):
    print(json.dumps(result, ensure_ascii=False))


def initialize(settings_path, mailbox, start_after):
    mailbox = mailbox.lower().strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", mailbox):
        raise ValueError("Supply the Gmail account address which the connector must match.")
    lower = datetime.now(timezone.utc) - timedelta(days=1)
    if start_after:
        lower = datetime.fromisoformat(start_after)
        if lower.tzinfo is None or lower > datetime.now(timezone.utc):
            raise ValueError("Start time must be in the past with an explicit UTC offset.")
    settings_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    with os.fdopen(os.open(settings_path, flags, 0o600), "w") as file:
        json.dump({"expected_mailbox": mailbox, "rules_version": RULES_VERSION,
                   "bootstrap_after_epoch": int(lower.timestamp())}, file, indent=2)
        file.write("\n")
    return {"initialized": True, "start_local": iso_local(int(lower.timestamp()))}


def setup(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    os.close(os.open(path, flags, 0o600))
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    return db


def utc_seconds():
    return int(datetime.now(timezone.utc).timestamp())


def iso_local(timestamp):
    return datetime.fromtimestamp(timestamp, TZ).isoformat()


def plan(db, now, settings):
    checkpoint = db.execute("SELECT upper FROM checkpoint").fetchone()
    lower = checkpoint["upper"] if checkpoint else settings["bootstrap_after_epoch"]
    return {
        "expected_mailbox": settings["expected_mailbox"],
        "rules_version": settings["rules_version"],
        "after": lower - 1,
        "before": now,
        "start_local": iso_local(lower),
        "end_local": iso_local(now),
        "gmail_query": f"in:inbox -in:trash -in:spam -from:me after:{lower - 1} before:{now}",
        "labels": LABELS,
    }


def find(db, source_id):
    row = db.execute("SELECT * FROM triage WHERE source_id = ?", (source_id,)).fetchone()
    return dict(row) if row else None


def record(db, args, now):
    initial = find(db, args.source_id)
    if initial and (initial["thread_id"] != args.thread_id or initial["is_fixture"] != int(args.fixture)):
        raise ValueError("source ID is already bound to a different thread or fixture status")
    short = sys.stdin.read(602).rstrip("\n") if args.summary_stdin else None
    if short is not None and (not short or len(short) > 600 or re.search(r"[\r\n@<>]|(?:https?://|\b\d{7,}\b)", short)):
        raise ValueError("Pass a one-line sanitized summary of at most 600 characters.")
    with db:
        db.execute(
            """INSERT INTO triage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_id) DO UPDATE SET
               result=CASE WHEN triage.result = 'drafted' THEN triage.result ELSE excluded.result END,
               safe_summary=COALESCE(triage.safe_summary, excluded.safe_summary),
               last_seen=excluded.last_seen""",
            (args.source_id, args.thread_id, args.category, args.category, args.result,
             short, int(args.fixture), now, now),
        )
    return find(db, args.source_id)


def correct(db, source_id, category, now):
    row = find(db, source_id)
    if row is None:
        raise ValueError("source ID is absent")
    if row["category"] != category:
        with db:
            db.execute("INSERT OR IGNORE INTO corrections VALUES (?, ?, ?, ?)",
                       (source_id, now, row["category"], category))
            db.execute("UPDATE triage SET category = ?, last_seen = ? WHERE source_id = ?",
                       (category, now, source_id))
    return find(db, source_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init")
    init.add_argument("--mailbox", required=True)
    init.add_argument("--start-after", help="ISO-8601 timestamp with an explicit UTC offset")
    sub.add_parser("plan")
    sub.add_parser("recent").add_argument("--days", type=int, default=14)
    sub.add_parser("lookup").add_argument("source_id")
    sub.add_parser("commit").add_argument("before_epoch", type=int)
    rec = sub.add_parser("record")
    rec.add_argument("source_id")
    rec.add_argument("thread_id")
    rec.add_argument("category", choices=LABELS)
    rec.add_argument("result", choices=RESULTS)
    rec.add_argument("--fixture", action="store_true")
    rec.add_argument("--summary-stdin", action="store_true")
    corr = sub.add_parser("correct")
    corr.add_argument("source_id")
    corr.add_argument("category", choices=LABELS)
    export = sub.add_parser("export")
    export.add_argument("--include-fixtures", action="store_true")
    args = parser.parse_args()
    state = args.state_dir.resolve()
    settings_path = state / "settings.json"
    if args.action == "init":
        write(initialize(settings_path, args.mailbox, args.start_after))
        return
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    now = utc_seconds()
    with setup(state / "triage.sqlite3") as db:
        if args.action == "plan":
            write(plan(db, now, settings))
        elif args.action == "lookup":
            write(find(db, args.source_id))
        elif args.action == "recent":
            rows = db.execute("SELECT * FROM triage WHERE first_seen >= ? AND is_fixture = 0 ORDER BY first_seen", (now - args.days * 86400,))
            write([dict(row) for row in rows])
        elif args.action == "record":
            write(record(db, args, now))
        elif args.action == "correct":
            write(correct(db, args.source_id, args.category, now))
        elif args.action == "commit":
            if not 0 < args.before_epoch <= now:
                parser.error("checkpoint must be a past Unix timestamp")
            db.execute("INSERT INTO checkpoint VALUES (1, ?) ON CONFLICT(singleton) DO UPDATE SET upper=max(upper, excluded.upper)", (args.before_epoch,))
            write({"checkpoint_local": iso_local(db.execute("SELECT upper FROM checkpoint").fetchone()["upper"])})
        elif args.action == "export":
            rows = db.execute("SELECT * FROM triage WHERE is_fixture = 0 OR ? ORDER BY first_seen", (int(args.include_fixtures),))
            feedback_path = state / "draft-feedback.sqlite3"
            feedback = sqlite3.connect(f"{feedback_path.as_uri()}?mode=ro", uri=True) if feedback_path.is_file() else None
            try:
                if feedback is not None:
                    feedback.row_factory = sqlite3.Row
                for row in rows:
                    item = dict(row)
                    source = (item["source_id"],)
                    item["classification_corrections"] = [
                        dict(correction) for correction in db.execute(
                            "SELECT observed_at, previous_category, category FROM corrections WHERE source_id = ? ORDER BY observed_at", source
                        )
                    ]
                    item["draft_feedback"] = [] if feedback is None else [
                        dict(event) for event in feedback.execute(
                            """SELECT at, kind, tag, category, summary, before_message_id, after_message_id
                               FROM events WHERE source_id = ? AND kind IN
                               ('revision_changed', 'revision_note', 'user_feedback', 'missing', 'reappeared') ORDER BY id""",
                            source,
                        )
                    ]
                    write(item)
            finally:
                if feedback is not None:
                    feedback.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError) as error:
        sys.exit(str(error))
