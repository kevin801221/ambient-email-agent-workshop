"""Command-line entry points. Requires only Python's standard library."""

import argparse
import json
import math
import sqlite3
import sys
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import DRAFT_KINDS, STYLES, Message, classify
from .store import InboxStore
from .streams import ingest_file, watch


DEFAULT_MAILBOX = "team@example.test"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ambient Email Agent 離線信箱實驗")
    parser.add_argument("--db", default="workshop.sqlite3", help="SQLite 資料庫路徑")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="以暫存資料庫示範完整流程，可重複執行")
    evaluation = commands.add_parser("eval", help="比對合成信件的預期分流與類別")
    evaluation.add_argument("--cases", type=Path)
    ingest = commands.add_parser("ingest", help="匯入每行一封合成信的 JSONL")
    ingest.add_argument("file", type=Path)
    watcher = commands.add_parser("watch", help="監看目錄，定時載入新增或更新的 *.jsonl")
    watcher.add_argument("directory", type=Path)
    watcher.add_argument("--interval", type=float, default=1, help="掃描間隔秒數")
    watcher.add_argument("--cycles", type=int, help="掃描輪數，預設持續到 Ctrl+C")
    for name, description in (("list", "列出合成信件"), ("show", "顯示單封信件與原始草稿"),
                              ("review", "人工核准或退回"), ("outbox", "查看本機模擬寄件匣"),
                              ("learn", "從人工定稿與原稿的差異擷取格式偏好"),
                              ("remember", "儲存已確認的回覆格式偏好")):
        command = commands.add_parser(name, help=description)
        command.add_argument("--mailbox", default=DEFAULT_MAILBOX, type=str.lower)
        if name in ("show", "review", "learn"):
            command.add_argument("message_id")
        if name == "learn":
            command.add_argument("--confirm", action="store_true", help="同意套用這項格式偏好")
        if name == "review":
            decisions = command.add_mutually_exclusive_group(required=True)
            decisions.add_argument("--approve", action="store_true")
            decisions.add_argument("--reject", action="store_true")
            command.add_argument("--edit-file", type=Path, help="核准並採用此 UTF-8 純文字回覆")
        if name == "remember":
            command.add_argument("--kind", choices=DRAFT_KINDS, required=True)
            command.add_argument("--style", choices=STYLES, required=True)
            command.add_argument("--confirm", action="store_true")
    return parser


def evaluate(path=None) -> int:
    dataset = path or files("ambient_email").joinpath("data", "triage_cases.jsonl")
    passed = total = 0
    with dataset.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            case = json.loads(line)
            msg = Message.from_dict({**case, "id": str(number), "mailbox": DEFAULT_MAILBOX,
                                     "sender": "fixture@example.test"})
            actual = classify(msg)
            expected = (case["route"], case["kind"])
            match = actual == expected
            total += 1
            passed += int(match)
            print(f"{'PASS' if match else 'FAIL'} {msg.subject} | 預期 {expected} | 實際 {actual}")
    if total == 0:
        raise ValueError("評估集至少要有一筆案例")
    print(f"分流與分類皆符合：{passed}/{total}。此數字僅代表這組合成測例。")
    return int(passed != total)


def demo() -> int:
    def message(identifier: str, subject: str) -> Message:
        return Message(identifier, DEFAULT_MAILBOX, "client@example.test", subject, "請參考主旨。")

    with TemporaryDirectory() as directory, InboxStore(Path(directory) / "demo.sqlite3") as store:
        for msg in (message("demo-001", "本週電子報"), message("demo-002", "變更收款帳戶"),
                    message("demo-003", "想了解專案進度")):
            row, _ = store.ingest(msg)
            print(f"{row['id']} | {row['route']} | {row['status']}")
        print("\n第一次草稿\n" + store.show(DEFAULT_MAILBOX, "demo-003")["draft"])
        print("\n示範人工修改並核准（腳本重播，所有資料只在本機）")
        corrected = "您好，\n\n- 我已收到進度詢問。\n- 請問想優先了解哪個里程碑？\n\n謝謝。"
        store.review(DEFAULT_MAILBOX, "demo-003", "approve", corrected)
        print("模擬寄件匣：", len(store.outbox(DEFAULT_MAILBOX)), "封")
        candidate = store.learn(DEFAULT_MAILBOX, "demo-003")
        print(f"從 {candidate['source_id']} 的定稿提出格式偏好：{candidate['style']}")
        store.learn(DEFAULT_MAILBOX, "demo-003", confirmed=True)
        next_row, _ = store.ingest(message("demo-004", "另一個專案的進度"))
        print("\n使用者確認進度信採條列格式後，下一封的草稿\n" + next_row["draft"])
        _, created = store.ingest(message("demo-004", "另一個專案的進度"))
        print(f"重播同一事件：{'新增' if created else '略過重複'}。")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "demo":
            return demo()
        if args.command == "eval":
            return evaluate(args.cases)
        with InboxStore(args.db) as store:
            if args.command == "ingest":
                return int(ingest_file(store, args.file) > 0)
            if args.command == "watch":
                if not math.isfinite(args.interval) or args.interval <= 0 or (args.cycles is not None and args.cycles < 1):
                    raise ValueError("--interval 必須為有限正數，--cycles 至少為 1")
                return watch(store, args.directory, args.interval, args.cycles)
            if args.command == "show":
                print(json.dumps(store.show(args.mailbox, args.message_id), ensure_ascii=False, indent=2))
            elif args.command == "list":
                rows = store.list_messages(args.mailbox)
                for row in rows:
                    print(f"{row['id']} | {row['route']} | {row['status']} | {row['subject']}")
                if not rows:
                    print("此信箱目前沒有信件。")
            elif args.command == "review":
                body = args.edit_file.read_text(encoding="utf-8") if args.edit_file else None
                status = store.review(args.mailbox, args.message_id,
                                      "approve" if args.approve else "reject", body)
                print(f"{args.message_id} | {status}")
            elif args.command == "outbox":
                print(json.dumps(store.outbox(args.mailbox), ensure_ascii=False, indent=2))
            elif args.command == "learn":
                result = store.learn(args.mailbox, args.message_id, confirmed=args.confirm)
                if result is None:
                    print("原稿與定稿的格式相同，沒有新的格式偏好。")
                else:
                    label = "已有確認紀錄" if result["recorded"] else "候選，待 --confirm 確認"
                    print(f"{label} | 依據 {result['source_id']} | "
                          f"{result['mailbox']} | {result['kind']} | {result['style']}")
            elif args.command == "remember":
                store.remember(args.mailbox, args.kind, args.style, confirmed=args.confirm)
                print(f"已記住 {args.mailbox} 的 {args.kind} 回覆格式：{args.style}。")
    except KeyboardInterrupt:
        print("\n已停止。")
        return 0
    except (OSError, TypeError, ValueError, KeyError, sqlite3.Error) as exc:
        print(f"無法完成：{exc}", file=sys.stderr)
        return 1
    return 0
