"""Normalize recorded mailbox notifications and fetched messages. Local files only."""

import argparse
import base64
import binascii
import hmac
import json
from email.utils import parseaddr
from pathlib import Path
from urllib.parse import unquote

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def decode_base64url(value):
    padded = value + "=" * (-len(value) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True).decode("utf-8")


def text_parts(part):
    if part.get("filename"):
        return
    if part.get("mimeType") == "text/plain":
        data = part.get("body", {}).get("data")
        if data:
            yield decode_base64url(data)
    else:
        for child in part.get("parts", []):
            yield from text_parts(child)


def gmail_rows(binding, batch, fetched):
    notice = batch["notification"]
    require(notice["subscription"] == binding["subscription"], "Pub/Sub 訂閱與綁定不符")
    event = json.loads(decode_base64url(notice["message"]["data"]))
    require(event["emailAddress"].lower() == binding["mailbox"].lower(), "Gmail 通知信箱不符")
    history = batch["history_response"]
    require(not history.get("nextPageToken"), "教材需要完整的 history 頁面")
    baseline, latest = int(batch["previous_history_id"]), int(history["historyId"])
    require(latest >= int(event["historyId"]) and latest >= baseline, "歷史資料未覆蓋通知")
    message_ids = []
    for change in history.get("history", []):
        require(baseline < int(change["id"]) <= latest, "異動不在本次 history 範圍")
        message_ids.extend(entry["message"]["id"] for entry in change.get("messagesAdded", []))
    for message_id in dict.fromkeys(message_ids):
        message = fetched[message_id]
        if "INBOX" not in message["labelIds"]:
            continue
        payload = message["payload"]
        headers = {h["name"].lower(): h["value"] for h in payload["headers"]}
        sender = parseaddr(headers["from"])[1]
        body = "\n".join(text_parts(payload))
        yield row("gmail", binding, message_id, sender, headers["subject"], body)


def outlook_rows(binding, batch, fetched):
    seen = set()
    for notice in batch["notification"]["value"]:
        require(notice["subscriptionId"] == binding["subscription"], "Graph 訂閱與綁定不符")
        require(notice["tenantId"] == binding["tenant"], "Graph tenant 與綁定不符")
        require(hmac.compare_digest(notice["clientState"], binding["client_state"]),
                "Graph clientState 與綁定不符")
        require(notice["changeType"] == "created", "教材只接受 created 通知")
        data = notice["resourceData"]
        require(data["@odata.type"].lower() == "#microsoft.graph.message", "資源型別不符")
        message_id = data["id"]
        path = notice["resource"].strip("/").split("/", 3)
        require(len(path) == 4 and path[0].lower() == "users" and
                path[1].lower() == binding["resource_user"].lower() and
                path[2].lower() == "messages" and unquote(path[3]) == message_id,
                "Graph 資源路徑與使用者或訊息 ID 不符")
        if message_id in seen:
            continue
        seen.add(message_id)
        message = fetched[message_id]
        require(message["body"]["contentType"].lower() == "text", "教材需要已取得的純文字本文")
        yield row("outlook", binding, message_id, message["from"]["emailAddress"]["address"],
                  message["subject"], message["body"]["content"])


def row(provider, binding, message_id, sender, subject, body):
    require(all(isinstance(v, str) and v.strip() for v in (message_id, sender, subject, body)),
            "訊息 ID、寄件者、主旨與純文字本文都要有值")
    return {"id": f"{provider}:{message_id}", "mailbox": binding["mailbox"].lower(),
            "sender": sender.strip(), "subject": subject.strip(), "body": body.strip()}


def normalize(provider, binding, batch):
    require(batch["fetch_mailbox"].lower() == binding["mailbox"].lower(), "讀取的信箱與綁定不符")
    fetched = {item["id"]: item for item in batch["fetched_messages"]}
    require(len(fetched) == len(batch["fetched_messages"]), "輸入中有重複的已讀取信件 ID")
    convert = {"gmail": gmail_rows, "outlook": outlook_rows}[provider]
    return list(convert(binding, batch, fetched))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description="將合成通知與預取內容轉為核心 CLI 所用的 JSONL")
    parser.add_argument("provider", choices=("gmail", "outlook"))
    parser.add_argument("--input", type=Path, help="通知與預取結果的 JSON 紀錄")
    parser.add_argument("--bindings", type=Path, default=FIXTURES / "bindings.json")
    parser.add_argument("--output", type=Path, help="寫入新的 UTF-8 JSONL 檔案，預設輸出到終端機")
    args = parser.parse_args()
    try:
        binding = read_json(args.bindings)[args.provider]
        batch = read_json(args.input or FIXTURES / f"{args.provider}.json")
        records = normalize(args.provider, binding, batch)
        text = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as destination:
                destination.write(text)
        else:
            print(text, end="")
    except (KeyError, ValueError, OSError, TypeError, AttributeError, binascii.Error) as error:
        parser.exit(2, f"轉換失敗：{error}\n")


if __name__ == "__main__":
    main()
