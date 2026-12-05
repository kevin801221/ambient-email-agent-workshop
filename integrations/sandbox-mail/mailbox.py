"""Create, inspect and send one fixed self-addressed exercise in a test mailbox."""
import argparse
import base64
import json
import os
import re
import sqlite3
import sys
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses
from urllib import error, parse, request

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GRAPH = "https://graph.microsoft.com/v1.0/me"
TEXT = "這是一封 Ambient Email Agent 課堂驗收信。內容使用合成資料。"


def api(method, url, token, payload=None, extra_headers=None):
    headers = {"Authorization": "Bearer " + token, **(extra_headers or {})}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    req = request.Request(url, data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=20) as response:
            body = response.read()
            return json.loads(body) if body else {}
    except error.HTTPError as exc:
        raise ValueError(f"供應商回應 HTTP {exc.code}，請檢查授權與該筆工作的狀態。") from exc


def identity(provider, token):
    if provider == "gmail":
        return api("GET", GMAIL + "/profile", token)["emailAddress"].casefold()
    profile = api("GET", GRAPH + "?$select=mail,userPrincipalName", token)
    return (profile.get("mail") or profile["userPrincipalName"]).casefold()


def draft(provider, account, subject, token):
    if provider == "gmail":
        mail = EmailMessage()
        mail["To"] = account
        mail["Subject"] = subject
        mail.set_content(TEXT)
        raw = base64.urlsafe_b64encode(mail.as_bytes(policy=policy.SMTP)).decode()
        return api("POST", GMAIL + "/drafts", token, {"message": {"raw": raw}})["id"]
    payload = {"subject": subject, "body": {"contentType": "Text", "content": TEXT},
               "toRecipients": [{"emailAddress": {"address": account}}]}
    return api("POST", GRAPH + "/messages", token, payload)["id"]


def inspect_draft(provider, remote_id, token):
    rid = parse.quote(remote_id, safe="")
    if provider == "gmail":
        obj = api("GET", GMAIL + "/drafts/" + rid + "?format=raw", token)
        raw = obj["message"]["raw"]
        msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw + "==="))
        destinations = [addr.casefold() for _, addr in getaddresses(
            [str(v) for k in ("to", "cc", "bcc") for v in msg.get_all(k, [])])]
        if msg.is_multipart() or msg.get_content_type() != "text/plain" or msg.get_content_disposition() == "attachment":
            raise ValueError("草稿的內容格式或附件已變更。")
        return str(msg["subject"]), destinations, msg.get_content().strip()
    fields = "isDraft,subject,body,toRecipients,ccRecipients,bccRecipients,hasAttachments"
    obj = api("GET", GRAPH + "/messages/" + rid + "?$select=" + fields, token,
              extra_headers={"Prefer": 'outlook.body-content-type="text"'})
    if not obj.get("isDraft") or obj.get("hasAttachments") or obj["body"]["contentType"].casefold() != "text":
        raise ValueError("請核對遠端草稿狀態、格式與附件。")
    destinations = [r["emailAddress"]["address"].casefold() for k in
                    ("toRecipients", "ccRecipients", "bccRecipients") for r in obj.get(k, [])]
    return obj["subject"], destinations, obj["body"]["content"].strip()


def send(provider, remote_id, token):
    if provider == "gmail":
        return api("POST", GMAIL + "/drafts/send", token, {"id": remote_id})
    return api("POST", GRAPH + "/messages/" + parse.quote(remote_id, safe="") + "/send", token)


def process(db, provider, run_id, action, token, confirm=None):
    if not re.fullmatch(r"[A-Za-z0-9-]{1,40}", run_id):
        raise ValueError("run 僅接受 1–40 位英數與連字號。")
    subject = "[Ambient Workshop] " + run_id
    account = identity(provider, token)
    key = (provider, account, run_id)
    db.execute("""CREATE TABLE IF NOT EXISTS attempts
               (provider TEXT, mailbox TEXT, run TEXT, state TEXT, remote_id TEXT,
                PRIMARY KEY(provider,mailbox,run))""")
    where = " WHERE provider=? AND mailbox=? AND run=?"
    if action == "draft":
        try:
            with db:
                db.execute("INSERT INTO attempts VALUES (?,?,?,'creating',NULL)", key)
        except sqlite3.IntegrityError as exc:
            raise ValueError("這個 run 已有紀錄。請執行 status，並用主旨查詢遠端草稿。") from exc
        remote_id = draft(provider, account, subject, token)
        with db:
            db.execute("UPDATE attempts SET remote_id=?,state='draft'" + where, (remote_id, *key))
        return {"state": "draft", "subject": subject, "to": account}
    row = db.execute("SELECT state,remote_id FROM attempts" + where, key).fetchone()
    if not row:
        raise ValueError("這個帳號尚未建立此 run。")
    state, remote_id = row
    if action == "status" or state != "draft":
        if action == "send":
            raise ValueError("這筆工作不在可寄送狀態。請到遠端草稿與寄件備份對帳。")
        return {"state": state, "subject": subject, "to": account}
    actual = inspect_draft(provider, remote_id, token)
    if actual != (subject, [account], TEXT):
        raise ValueError("遠端的主旨、唯一收件人或內文與課堂範本不符。")
    if action == "inspect":
        return {"subject": subject, "to": account, "body": TEXT}
    if not confirm or confirm.casefold() != account:
        raise ValueError("寄出需要以 --confirm-to 指定目前登入的測試信箱本人。")
    with db:
        claimed = db.execute("UPDATE attempts SET state='sending_unknown'" + where +
                             " AND state='draft'", key).rowcount
    if claimed != 1:
        raise ValueError("此工作正在其他程序進行，請查詢狀態。")
    send(provider, remote_id, token)
    with db:
        db.execute("UPDATE attempts SET state='accepted'" + where, key)
    return {"state": "accepted", "subject": subject, "to": account}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=("gmail", "outlook"))
    parser.add_argument("action", choices=("draft", "inspect", "send", "status"))
    parser.add_argument("--run", required=True)
    parser.add_argument("--journal", default="sandbox-mail.sqlite3")
    parser.add_argument("--confirm-to")
    args = parser.parse_args()
    token = os.environ.get("WORKSHOP_MAIL_TOKEN")
    if not token:
        parser.error("請從自己的測試帳號授權流程取得短效 access token，存入 WORKSHOP_MAIL_TOKEN。")
    db = sqlite3.connect(args.journal)
    try:
        result = process(db, args.provider, args.run, args.action, token, args.confirm_to)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
