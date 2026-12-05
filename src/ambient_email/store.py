"""SQLite persistence. A reviewed reply only writes to the local simulated outbox."""

import sqlite3
from dataclasses import asdict
from pathlib import Path

from .core import DRAFT_KINDS, STYLES, Message, classify, render_draft


class InboxStore:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(path, isolation_level="IMMEDIATE", timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS messages (
                mailbox TEXT NOT NULL,
                id TEXT NOT NULL,
                sender TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                route TEXT NOT NULL,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                draft TEXT,
                PRIMARY KEY (mailbox, id)
            );
            CREATE TABLE IF NOT EXISTS preferences (
                mailbox TEXT NOT NULL,
                kind TEXT NOT NULL,
                style TEXT NOT NULL,
                PRIMARY KEY (mailbox, kind)
            );
            CREATE TABLE IF NOT EXISTS preference_feedback (
                mailbox TEXT NOT NULL,
                message_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                style TEXT NOT NULL,
                PRIMARY KEY (mailbox, message_id),
                FOREIGN KEY (mailbox, message_id) REFERENCES messages(mailbox, id)
            );
            CREATE TABLE IF NOT EXISTS outbox (
                mailbox TEXT NOT NULL,
                message_id TEXT NOT NULL,
                recipient TEXT NOT NULL,
                body TEXT NOT NULL,
                PRIMARY KEY (mailbox, message_id),
                FOREIGN KEY (mailbox, message_id) REFERENCES messages(mailbox, id)
            );
        """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def ingest(self, message: Message) -> tuple[dict, bool]:
        """Return (stored message, created). Retries preserve the reviewed result."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                "SELECT * FROM messages WHERE mailbox=? AND id=?", (message.mailbox, message.id)
            ).fetchone()
            if row is not None:
                if any(row[key] != value for key, value in asdict(message).items()):
                    raise ValueError(f"事件 {message.id} 已存在且內容不同，請檢查來源")
                return dict(row), False
            route, kind = classify(message)
            status = {"draft": "pending_review", "ignore": "ignored", "notify": "notified"}[route]
            draft = None
            if route == "draft":
                preference = self.db.execute(
                    "SELECT style FROM preferences WHERE mailbox=? AND kind=?",
                    (message.mailbox, kind),
                ).fetchone()
                draft = render_draft(message, kind, preference["style"] if preference else "paragraph")
            self.db.execute(
                """INSERT INTO messages (mailbox,id,sender,subject,body,route,kind,status,draft)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (message.mailbox, message.id, message.sender, message.subject, message.body,
                 route, kind, status, draft),
            )
            return self.show(message.mailbox, message.id), True

    def show(self, mailbox: str, message_id: str) -> dict:
        row = self.db.execute(
            "SELECT * FROM messages WHERE mailbox=? AND id=?", (mailbox, message_id)
        ).fetchone()
        if row is None:
            raise ValueError(f"信箱 {mailbox} 找不到信件 {message_id}")
        return dict(row)

    def list_messages(self, mailbox: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM messages WHERE mailbox=? ORDER BY rowid", (mailbox,)
        )
        return [dict(row) for row in rows]

    def review(self, mailbox: str, message_id: str, decision: str, edited_body: str | None = None) -> str:
        if decision not in ("approve", "reject"):
            raise ValueError("審核決策須為 approve 或 reject")
        if edited_body is not None and (decision != "approve" or not edited_body.strip()):
            raise ValueError("只有核准時可以提供非空白的修正版回覆")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            message = self.show(mailbox, message_id)
            status = "sent_simulated" if decision == "approve" else "rejected"
            if message["status"] == status:
                if edited_body is not None:
                    prior = self.db.execute(
                        "SELECT body FROM outbox WHERE mailbox=? AND message_id=?",
                        (mailbox, message_id),
                    ).fetchone()
                    if prior["body"] != edited_body.strip():
                        raise ValueError("此信已模擬寄送，新的修正內容與既有寄件不同")
                return status
            if message["status"] != "pending_review":
                raise ValueError(f"目前狀態 {message['status']} 無法執行 {decision}")
            if decision == "approve":
                body = edited_body.strip() if edited_body is not None else message["draft"]
                self.db.execute(
                    "INSERT INTO outbox (mailbox,message_id,recipient,body) VALUES (?,?,?,?)",
                    (mailbox, message_id, message["sender"], body),
                )
            self.db.execute(
                "UPDATE messages SET status=? WHERE mailbox=? AND id=?", (status, mailbox, message_id)
            )
            return status

    def outbox(self, mailbox: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM outbox WHERE mailbox=? ORDER BY rowid", (mailbox,))
        return [dict(row) for row in rows]

    def remember(self, mailbox: str, kind: str, style: str, *, confirmed: bool) -> None:
        if not confirmed:
            raise ValueError("請先確認此格式可套用至這個信箱同類型的未來郵件，再加上 --confirm")
        if kind not in DRAFT_KINDS or style not in STYLES:
            raise ValueError("未支援的郵件類型或偏好格式")
        with self.db:
            self._set_preference(mailbox, kind, style)

    def _set_preference(self, mailbox: str, kind: str, style: str) -> None:
        self.db.execute(
            """INSERT INTO preferences (mailbox,kind,style) VALUES (?,?,?)
               ON CONFLICT (mailbox,kind) DO UPDATE SET style=excluded.style""",
            (mailbox, kind, style),
        )

    def learn(self, mailbox: str, message_id: str, *, confirmed: bool = False) -> dict | None:
        """Compare an approved edit with its original draft; extract only layout."""
        def style_of(text: str) -> str:
            count = sum(line.lstrip().startswith(("- ", "* ", "• ")) for line in text.splitlines())
            return "bullets" if count >= 2 else "paragraph"

        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            message = self.show(mailbox, message_id)
            if message["status"] != "sent_simulated":
                raise ValueError("需先人工核准修正版回覆，才能用這封信學習偏好")
            reply = self.db.execute(
                "SELECT body FROM outbox WHERE mailbox=? AND message_id=?", (mailbox, message_id)
            ).fetchone()
            style = style_of(reply["body"])
            if style == style_of(message["draft"]):
                return None
            evidence = self.db.execute(
                "SELECT 1 FROM preference_feedback WHERE mailbox=? AND message_id=?", (mailbox, message_id)
            ).fetchone()
            if confirmed and evidence is None:
                self.db.execute(
                    "INSERT INTO preference_feedback (mailbox,message_id,kind,style) VALUES (?,?,?,?)",
                    (mailbox, message_id, message["kind"], style),
                )
                self._set_preference(mailbox, message["kind"], style)
            return {"mailbox": mailbox, "kind": message["kind"], "style": style,
                    "source_id": message_id, "recorded": confirmed or evidence is not None}
