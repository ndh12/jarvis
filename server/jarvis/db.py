"""SQLite 저장소. 1인용이라 동기 sqlite3 + 짧은 트랜잭션으로 충분하다."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("JARVIS_DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "jarvis.db"
TZ = ZoneInfo(os.environ.get("JARVIS_TZ", "Asia/Seoul"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  due TEXT,                    -- YYYY-MM-DD (날짜 미지정이면 NULL)
  reminder TEXT,               -- YYYY-MM-DDTHH:MM
  routine TEXT,                -- daily | weekdays | weekly
  note TEXT,
  subtasks TEXT NOT NULL DEFAULT '[]',  -- JSON [{title, done}]
  archived INTEGER NOT NULL DEFAULT 0,
  deleted_at TEXT,             -- 삭제해도 보관함에서 복원 가능
  done_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  date TEXT NOT NULL,          -- YYYY-MM-DD
  time TEXT NOT NULL,          -- HH:MM
  title TEXT NOT NULL,
  created_at TEXT NOT NULL,
  place TEXT
);
CREATE TABLE IF NOT EXISTS kv (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deposits (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,          -- 거래처
  note TEXT NOT NULL DEFAULT '',
  amount INTEGER,              -- 원. 모르면 NULL
  due TEXT,                    -- 입금 예정일
  paid_at TEXT,                -- 입금 확인일(NULL = 미입금)
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '새 대화',
  saved INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role TEXT NOT NULL,          -- user | assistant
  text TEXT NOT NULL,
  meta TEXT,                   -- JSON: 실행한 액션 결과 등
  created_at TEXT NOT NULL,
  conversation_id TEXT
);
CREATE TABLE IF NOT EXISTS quotes (
  id TEXT PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,   -- Q-YYYYMMDD-NN
  customer TEXT NOT NULL,
  margin_pct TEXT NOT NULL,    -- Decimal 문자열
  shipping INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,        -- pending | approved | rejected
  note TEXT,
  created_at TEXT NOT NULL,
  decided_at TEXT,
  title TEXT
);
CREATE TABLE IF NOT EXISTS quote_lines (
  id TEXT PRIMARY KEY,
  quote_id TEXT NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  name TEXT NOT NULL,
  qty INTEGER NOT NULL,
  cost_price INTEGER,          -- 매입 단가(원). NULL = 확인 필요
  source TEXT                  -- 단가 출처 메모
);
CREATE TABLE IF NOT EXISTS price_cache (
  source TEXT NOT NULL,
  query TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  results TEXT NOT NULL,       -- JSON [Product]
  PRIMARY KEY (source, query)
);
CREATE TABLE IF NOT EXISTS price_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  product_no TEXT NOT NULL,
  name TEXT NOT NULL,
  price INTEGER NOT NULL,
  in_stock INTEGER NOT NULL,
  fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS price_history_product ON price_history (source, product_no, fetched_at);
CREATE TABLE IF NOT EXISTS parts (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  model TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '컴퓨터 부품',
  brand TEXT NOT NULL DEFAULT '',
  location TEXT NOT NULL DEFAULT '',  -- 선반·칸
  target INTEGER NOT NULL DEFAULT 0,  -- 보충 목표 수량(직접 설정)
  sale_price INTEGER,
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT NOT NULL DEFAULT '',
  memo TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
-- 재고 수량·평균 매입가는 저장하지 않고 이 기록을 date, seq 순으로 다시 계산한다 (inventory.replay)
CREATE TABLE IF NOT EXISTS stock_moves (
  id TEXT PRIMARY KEY,
  seq INTEGER NOT NULL,            -- 같은 날짜 안의 순서
  part_id TEXT NOT NULL REFERENCES parts(id),
  kind TEXT NOT NULL,              -- 입고 | 조립 사용 | 수리 사용 | 고객 반품 | 구매처 반품 | 불량 | 분실 | 실사 증가 | 실사 감소 | 단가 조정
  qty INTEGER NOT NULL,
  unit_cost INTEGER,               -- 입고 단가 / 단가 조정 값
  supplier TEXT NOT NULL DEFAULT '',
  customer_id TEXT REFERENCES customers(id),
  note TEXT NOT NULL DEFAULT '',   -- 작업 내용·사유
  date TEXT NOT NULL,              -- YYYY-MM-DD
  created_at TEXT NOT NULL,
  updated_at TEXT,
  voided_at TEXT,                  -- 삭제 = 취소 표시
  by TEXT NOT NULL DEFAULT 'ui'    -- ui | agent | import
);
CREATE INDEX IF NOT EXISTS stock_moves_part ON stock_moves (part_id, date, seq);
-- 기록 수정·취소, 부품 정보·가격 수정의 전후 내용
CREATE TABLE IF NOT EXISTS inv_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  entity TEXT NOT NULL,            -- move | part
  entity_id TEXT NOT NULL,
  action TEXT NOT NULL,            -- edit | void | price
  before TEXT,
  after TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,
  detail TEXT NOT NULL
);
"""

# 기존 DB에 나중에 추가된 열 (table, column, type)
MIGRATIONS = [
    ("tasks", "due", "TEXT"), ("tasks", "reminder", "TEXT"), ("tasks", "routine", "TEXT"),
    ("tasks", "note", "TEXT"), ("tasks", "subtasks", "TEXT NOT NULL DEFAULT '[]'"),
    ("tasks", "archived", "INTEGER NOT NULL DEFAULT 0"), ("tasks", "deleted_at", "TEXT"),
    ("tasks", "done_at", "TEXT"), ("events", "place", "TEXT"),
    ("messages", "conversation_id", "TEXT"), ("quotes", "title", "TEXT"),
    ("quote_lines", "product_no", "TEXT"), ("quote_lines", "product_name", "TEXT"),
    ("quote_lines", "product_url", "TEXT"), ("quote_lines", "price_at", "TEXT"),
    ("quote_lines", "warn", "TEXT"),
    # 구글 캘린더: gcal_id = 구글 일정 id, origin = 'jarvis' | 'google', deleted_at = 구글에서 지울 때까지 보관
    ("events", "gcal_id", "TEXT"), ("events", "gcal_etag", "TEXT"),
    ("events", "origin", "TEXT NOT NULL DEFAULT 'jarvis'"), ("events", "deleted_at", "TEXT"),
    # 견적서 양식 (2026-12-07 견적조건): 발행 회사, 유효기간, 참조, 저장한 파일, 상품 요약 사양
    ("quotes", "issuer", "TEXT"), ("quotes", "valid_days", "INTEGER NOT NULL DEFAULT 3"),
    ("quotes", "reference", "TEXT"), ("quotes", "file_name", "TEXT"), ("quotes", "file_for", "TEXT"),
    ("quote_lines", "product_spec", "TEXT"),
]


def now() -> datetime:
    return datetime.now(TZ)


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def init() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)
        for table, col, typ in MIGRATIONS:
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with connect() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def execute(sql: str, params: tuple = ()) -> int:
    with connect() as c:
        return c.execute(sql, params).rowcount


def audit(kind: str, detail: dict[str, Any]) -> None:
    execute(
        "INSERT INTO audit (ts, kind, detail) VALUES (?,?,?)",
        (now_iso(), kind, json.dumps(detail, ensure_ascii=False)),
    )
