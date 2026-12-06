"""Local Gmail draft operation and revision ledger. No network or message content."""

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS drafts (
    source_id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    draft_id TEXT UNIQUE,
    message_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('reserved', 'present', 'missing'))
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES drafts(source_id),
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    tag TEXT,
    category TEXT,
    summary TEXT,
    before_message_id TEXT,
    after_message_id TEXT
);
"""

TAGS = ("tone", "factual_correction", "recipient", "classification", "missing_context", "other")


def gmail_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_+=/-]{1,256}", value):
        raise ValueError("Invalid ID. Pass only Gmail identifiers.")
    return value


def connect(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(fd)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def event(db, source, kind, *, tag=None, category=None, summary=None, before=None, after=None):
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute(
        """INSERT INTO events (source_id, at, kind, tag, category, summary, before_message_id, after_message_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (source, timestamp, kind, tag, category, summary, before, after),
    )


def reserve(db, source, thread):
    row = db.execute("SELECT thread_id, status FROM drafts WHERE source_id = ?", (source,)).fetchone()
    if row:
        if row["thread_id"] != thread:
            raise ValueError("The source identifier is already associated with another thread.")
        return {"can_create": False, "status": row["status"]}
    existing = db.execute(
        "SELECT 1 FROM drafts WHERE thread_id = ? AND status IN ('reserved', 'present')",
        (thread,),
    ).fetchone()
    if existing:
        return {"can_create": False, "status": "thread_in_use"}
    db.execute("INSERT INTO drafts (source_id, thread_id, status) VALUES (?, ?, 'reserved')", (source, thread))
    event(db, source, "reserved")
    return {"can_create": True, "status": "reserved"}


def record(db, source, draft_id, message_id):
    row = db.execute("SELECT status, draft_id FROM drafts WHERE source_id = ?", (source,)).fetchone()
    if row is None:
        raise ValueError("Reserve the source before recording its draft.")
    if row["status"] != "reserved":
        if row["draft_id"] != draft_id:
            raise ValueError("A different draft is already recorded for this source.")
        return {"recorded": False, "status": row["status"]}
    db.execute("UPDATE drafts SET status = 'present', draft_id = ?, message_id = ? WHERE source_id = ?",
               (draft_id, message_id, source))
    event(db, source, "created", after=message_id)
    return {"recorded": True, "status": "present"}


def read_snapshot(stream):
    contents = json.load(stream)
    if not isinstance(contents, list):
        raise ValueError("Snapshot must be a JSON array of draft and message identifiers only.")
    result = {}
    for item in contents:
        if not isinstance(item, dict) or not {"draft_id"} <= item.keys() <= {"draft_id", "message_id"}:
            raise ValueError("Snapshot entries must contain only draft_id and optional message_id.")
        draft_id = gmail_id(item["draft_id"])
        message_id = None if item.get("message_id") is None else gmail_id(item["message_id"])
        if draft_id in result and result[draft_id] != message_id:
            raise ValueError("Conflicting revisions for a draft. Refresh the snapshot.")
        result[draft_id] = message_id
    return result


def observe(db, snapshot, complete):
    changes = {"revisions": 0, "missing": 0, "reappeared": 0, "changed": []}
    rows = db.execute("SELECT * FROM drafts WHERE draft_id IS NOT NULL").fetchall()
    for row in rows:
        source = row["source_id"]
        draft_id = row["draft_id"]
        if draft_id not in snapshot:
            if complete and row["status"] == "present":
                db.execute("UPDATE drafts SET status = 'missing' WHERE source_id = ?", (source,))
                event(db, source, "missing", before=row["message_id"])
                changes["missing"] += 1
            continue
        current_id = snapshot[draft_id]
        if row["status"] == "missing":
            event(db, source, "reappeared", before=row["message_id"], after=current_id)
            changes["reappeared"] += 1
        if current_id and row["message_id"] and current_id != row["message_id"]:
            event(db, source, "revision_changed", before=row["message_id"], after=current_id)
            changes["revisions"] += 1
            changes["changed"].append({"source_id": source, "draft_id": draft_id,
                                       "before_message_id": row["message_id"], "after_message_id": current_id})
        db.execute("UPDATE drafts SET status = 'present', message_id = COALESCE(?, message_id) WHERE source_id = ?",
                   (current_id, source))
    return changes


def tag(db, source, tag_name, category, summary, observed):
    row = db.execute("SELECT draft_id, message_id FROM drafts WHERE source_id = ?", (source,)).fetchone()
    if row is None or row["draft_id"] is None:
        raise ValueError("Record the draft before tagging feedback.")
    if tag_name is None and category is None:
        raise ValueError("Explicit feedback needs a correction reason, an accepted category, or both.")
    kind = "revision_note" if observed else "user_feedback"
    event(db, source, kind, tag=tag_name, category=category, summary=summary, after=row["message_id"])
    return {"tagged": True}


def report(db, limit):
    drafts = [dict(row) for row in db.execute("SELECT * FROM drafts ORDER BY source_id")]
    events = [dict(row) for row in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))]
    return {"drafts": drafts, "events": events}


def category_slug(value):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", value):
        raise ValueError("Pass a preselected category slug, such as meeting or follow_up.")
    return value


def read_summary(stream):
    value = stream.read(302).rstrip("\n")
    if not value or len(value) > 300 or re.search(r"[\r\n@<>]|(?:https?://|\b\d{7,}\b)", value):
        raise ValueError("Pass a one-line sanitized summary of at most 300 characters.")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("reserve")
    command.add_argument("source_id", type=gmail_id)
    command.add_argument("thread_id", type=gmail_id)
    command = commands.add_parser("record")
    command.add_argument("source_id", type=gmail_id)
    command.add_argument("draft_id", type=gmail_id)
    command.add_argument("--message-id", type=gmail_id)
    command = commands.add_parser("observe")
    command.add_argument("--complete", action="store_true")
    command = commands.add_parser("tag")
    command.add_argument("source_id", type=gmail_id)
    command.add_argument("tag_name", nargs="?", choices=TAGS)
    command.add_argument("--category", type=category_slug)
    command.add_argument("--summary-stdin", action="store_true")
    command.add_argument("--observed", action="store_true", help="Record an inferred note, not confirmed user feedback.")
    command = commands.add_parser("report")
    command.add_argument("--limit", type=int, default=50, choices=range(1, 1001), metavar="1–1000")
    commands.add_parser("pending")
    args = parser.parse_args()
    snapshot = read_snapshot(sys.stdin) if args.command == "observe" else None
    summary = read_summary(sys.stdin) if args.command == "tag" and args.summary_stdin else None
    db = connect(args.db)
    try:
        with db:
            if args.command == "report":
                output = report(db, args.limit)
            elif args.command == "pending":
                output = {"pending": [dict(row) for row in db.execute(
                    "SELECT source_id, thread_id FROM drafts WHERE status = 'reserved' ORDER BY source_id"
                )]}
            else:
                db.execute("BEGIN IMMEDIATE")
                if args.command == "reserve":
                    output = reserve(db, args.source_id, args.thread_id)
                elif args.command == "record":
                    output = record(db, args.source_id, args.draft_id, args.message_id)
                elif args.command == "observe":
                    output = observe(db, snapshot, args.complete)
                else:
                    output = tag(db, args.source_id, args.tag_name, args.category, summary, args.observed)
        print(json.dumps(output, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, sqlite3.Error, OSError) as exc:
        sys.stderr.write(f"{exc}\n")
        sys.exit(1)
