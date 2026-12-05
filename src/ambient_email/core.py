"""Deterministic decision functions used in the offline exercise."""

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class Message:
    id: str
    mailbox: str
    sender: str
    subject: str
    body: str

    @classmethod
    def from_dict(cls, fields: Mapping[str, object]) -> "Message":
        if not isinstance(fields, Mapping):
            raise ValueError("每封信應為一個 JSON 物件")
        values = {}
        for key in ("id", "mailbox", "sender", "subject", "body"):
            value = fields.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"欄位 {key} 必須是非空白字串")
            values[key] = value.strip()
        values["mailbox"] = values["mailbox"].lower()
        return cls(**values)


def classify(message: Message) -> tuple[str, str]:
    """Return (route, kind). Financial or urgent requests take precedence."""
    content = f"{message.subject}\n{message.body}".casefold()
    if any(word in content for word in ("匯款", "收款帳戶", "信用卡", "bank account", "wire transfer")):
        return "notify", "finance"
    if any(word in content for word in ("緊急", "停機", "urgent", "outage")):
        return "notify", "urgent"
    if any(word in content for word in ("電子報", "取消訂閱", "newsletter", "unsubscribe")):
        return "ignore", "newsletter"
    if any(word in content for word in ("進度", "status update", "project update")):
        return "draft", "progress"
    if any(word in content for word in ("開會", "會議時間", "安排會議", "schedule a meeting")):
        return "draft", "meeting"
    return "notify", "other"


DRAFT_KINDS = ("progress", "meeting")
STYLES = ("paragraph", "bullets")


def render_draft(message: Message, kind: str, style: str = "paragraph") -> str:
    """Generate a Traditional Chinese acknowledgment using no inferred project facts."""
    if style not in STYLES:
        raise ValueError(f"未支援的回覆格式：{style}")
    if kind == "progress":
        lines = ("已收到您詢問專案進度的來信。", "請問您想優先了解哪項工作或哪個里程碑？")
    elif kind == "meeting":
        lines = ("已收到您的會議需求。", "請提供方便的時段、時區與預計討論事項。")
    else:
        raise ValueError(f"此分類不產生草稿：{kind}")
    body = "\n".join(f"- {line}" for line in lines) if style == "bullets" else "".join(lines)
    return f"您好，\n\n{body}\n\n謝謝。"
