"""Read synthetic JSONL events, including arrivals in a running directory watcher."""

import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import Callable

from .core import Message
from .store import InboxStore


def ingest_file(store: InboxStore, path: Path, emit: Callable[[str], None] = print) -> int:
    """Each line is an independent event. A bad line does not block later events."""
    failed = 0
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                message = Message.from_dict(json.loads(line))
                row, created = store.ingest(message)
            except ValueError as exc:
                print(f"{path.name}:{number} {exc}", file=sys.stderr, flush=True)
                failed += 1
            else:
                action = "新增" if created else "已處理"
                emit(f"{action} {row['id']} | {row['route']} | {row['status']}")
    return failed


def watch(store: InboxStore, directory: Path, interval: float, cycles: int | None) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    signatures = {}
    cycle = 0
    last_errors = {}
    print(f"監看 {directory} 中的 *.jsonl，按 Ctrl+C 結束。", flush=True)
    while cycles is None or cycle < cycles:
        files = set(directory.glob("*.jsonl"))
        for removed in signatures.keys() - files:
            signatures.pop(removed, None)
            last_errors.pop(removed, None)
        for path in sorted(files):
            try:
                stamp = path.stat()
                signature = (stamp.st_dev, stamp.st_ino, stamp.st_size, stamp.st_mtime_ns)
                if signature == signatures.get(path):
                    continue
                errors = ingest_file(store, path, lambda text: print(text, flush=True))
            except (OSError, UnicodeError, sqlite3.OperationalError) as exc:
                print(f"{path.name}：{exc}", file=sys.stderr, flush=True)
                last_errors[path] = True
                continue
            signatures[path] = signature
            last_errors[path] = bool(errors)
        cycle += 1
        if cycles is None or cycle < cycles:
            time.sleep(interval)
    return int(any(last_errors.values()))
