"""도메인 저장 로직. API 라우터와 에이전트 액션이 같은 함수를 쓴다."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from . import db, gcal

ROUTINES = {"daily": "매일", "weekdays": "평일", "weekly": "매주"}


# ---------- 할 일 ----------


def task_out(r: dict[str, Any]) -> dict[str, Any]:
    r = dict(r)
    r["done"] = bool(r["done"])
    r["archived"] = bool(r["archived"])
    try:
        r["subtasks"] = json.loads(r.get("subtasks") or "[]")
    except json.JSONDecodeError:
        r["subtasks"] = []
    return r


def tasks() -> list[dict[str, Any]]:
    return [task_out(r) for r in db.rows("SELECT * FROM tasks ORDER BY created_at")]


def get_task(tid: str) -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM tasks WHERE id = ?", (tid,))
    return task_out(found[0]) if found else None


def add_task(title: str, due: str | None = None, **extra: Any) -> dict[str, Any]:
    tid = db.new_id()
    db.execute(
        "INSERT INTO tasks (id, title, done, created_at, due, reminder, routine, note, subtasks)"
        " VALUES (?,?,0,?,?,?,?,?,?)",
        (
            tid, title.strip(), db.now_iso(), due or None, extra.get("reminder"),
            extra.get("routine"), extra.get("note"), json.dumps(extra.get("subtasks") or [], ensure_ascii=False),
        ),
    )
    return get_task(tid)  # type: ignore[return-value]


def _next_due(current: str | None, routine: str) -> str:
    d = date.fromisoformat(current) if current else db.now().date()
    if routine == "weekly":
        return (d + timedelta(days=7)).isoformat()
    d += timedelta(days=1)
    if routine == "weekdays":
        while d.weekday() >= 5:
            d += timedelta(days=1)
    return d.isoformat()


TASK_FIELDS = {"title", "due", "reminder", "routine", "note", "subtasks", "archived", "deleted_at"}


def update_task(tid: str, **fields: Any) -> dict[str, Any] | None:
    """할 일 수정. 루틴 할 일을 완료하면 다음 회차를 새로 만든다."""
    t = get_task(tid)
    if not t:
        return None
    sets: dict[str, Any] = {}
    for k, v in fields.items():
        if k not in TASK_FIELDS:
            continue
        if k == "subtasks":
            v = json.dumps(v or [], ensure_ascii=False)
        elif k == "archived":
            v = int(bool(v))
        elif isinstance(v, str):
            v = v.strip() or None
        if k == "routine" and v not in (None, *ROUTINES):
            v = None
        sets[k] = v
    if "done" in fields:
        done = bool(fields["done"])
        sets["done"] = int(done)
        sets["done_at"] = db.now_iso() if done else None
        if done and not t["done"] and t["routine"]:
            nxt = add_task(t["title"], _next_due(t["due"], t["routine"]), routine=t["routine"], note=t["note"])
            db.audit("task.routine", {"from": tid, "next": nxt["id"], "due": nxt["due"]})
    if sets:
        cols = ", ".join(f"{k} = ?" for k in sets)
        db.execute(f"UPDATE tasks SET {cols} WHERE id = ?", (*sets.values(), tid))
    return get_task(tid)


# ---------- 일정 ----------


EVENT_COLS = "id, date, time, title, place, origin"


def events(start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = f"SELECT {EVENT_COLS} FROM events WHERE deleted_at IS NULL"
    params: list[str] = []
    if start:
        sql += " AND date >= ?"
        params.append(start)
    if end:
        sql += " AND date <= ?"
        params.append(end)
    return db.rows(sql + " ORDER BY date, time", tuple(params))


def get_event(eid: str) -> dict[str, Any] | None:
    r = db.rows(f"SELECT {EVENT_COLS} FROM events WHERE id = ? AND deleted_at IS NULL", (eid,))
    return r[0] if r else None


def add_event(date_: str, time: str, title: str, place: str | None = None) -> str:
    eid = db.new_id()
    db.execute(
        "INSERT INTO events (id, date, time, title, created_at, place) VALUES (?,?,?,?,?,?)",
        (eid, date_, time, title.strip(), db.now_iso(), (place or "").strip() or None),
    )
    gcal.kick()
    return eid


def delete_event(eid: str) -> dict[str, Any] | None:
    """구글에 연결된 일정은 구글에서 지울 때까지 숨겨 두고, 아니면 바로 삭제."""
    e = get_event(eid)
    if not e:
        return None
    db.execute(
        "UPDATE events SET deleted_at = ? WHERE id = ? AND gcal_id IS NOT NULL", (db.now_iso(), eid)
    )
    db.execute("DELETE FROM events WHERE id = ? AND gcal_id IS NULL", (eid,))
    gcal.kick()
    return e


def overlaps(date_: str, time: str, exclude: str | None = None) -> list[dict[str, Any]]:
    """시작 시각이 1시간 안쪽으로 겹치는 같은 날 일정 (종일 일정은 제외)."""
    if not time:
        return []
    h, m = map(int, time.split(":"))
    t = h * 60 + m
    out = []
    for e in events(date_, date_):
        if e["id"] == exclude or not e["time"]:
            continue
        eh, em = map(int, e["time"].split(":"))
        if abs(eh * 60 + em - t) < 60:
            out.append(e)
    return out


# ---------- 입금 ----------


def deposits() -> list[dict[str, Any]]:
    return db.rows("SELECT * FROM deposits ORDER BY (paid_at IS NOT NULL), COALESCE(due, '9999'), created_at")


def get_deposit(did: str) -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM deposits WHERE id = ?", (did,))
    return found[0] if found else None


def add_deposit(name: str, note: str = "", amount: int | None = None, due: str | None = None) -> dict[str, Any]:
    did = db.new_id()
    db.execute(
        "INSERT INTO deposits (id, name, note, amount, due, created_at) VALUES (?,?,?,?,?,?)",
        (did, name.strip(), (note or "").strip(), amount if amount and amount > 0 else None, due or None, db.now_iso()),
    )
    db.audit("deposit.add", {"id": did, "name": name, "amount": amount})
    return get_deposit(did)  # type: ignore[return-value]


def set_paid(did: str, paid: bool) -> dict[str, Any] | None:
    d = get_deposit(did)
    if not d:
        return None
    db.execute("UPDATE deposits SET paid_at = ? WHERE id = ?", (db.now().date().isoformat() if paid else None, did))
    db.audit("deposit.paid" if paid else "deposit.unpaid", {"id": did, "name": d["name"], "amount": d["amount"]})
    return get_deposit(did)


# ---------- 대화 ----------


def conversation(cid: str) -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM conversations WHERE id = ?", (cid,))
    if not found:
        return None
    c = dict(found[0], saved=bool(found[0]["saved"]))
    c["messages"] = [
        {"id": m["id"], "role": m["role"], "text": m["text"], "meta": json.loads(m["meta"]) if m["meta"] else None, "created_at": m["created_at"]}
        for m in db.rows("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", (cid,))
    ]
    return c


def new_conversation() -> dict[str, Any]:
    cid = db.new_id()
    now = db.now_iso()
    db.execute("INSERT INTO conversations (id, title, saved, created_at, updated_at) VALUES (?, '새 대화', 0, ?, ?)", (cid, now, now))
    return conversation(cid)  # type: ignore[return-value]


def current_conversation(cid: str | None) -> dict[str, Any]:
    """요청한 대화, 없으면 가장 최근 대화, 그것도 없으면 새 대화."""
    if cid and (c := conversation(cid)):
        return c
    latest = db.rows("SELECT id FROM conversations ORDER BY updated_at DESC LIMIT 1")
    return conversation(latest[0]["id"]) if latest else new_conversation()  # type: ignore[return-value]


def saved_conversations() -> list[dict[str, Any]]:
    out = []
    for c in db.rows("SELECT * FROM conversations WHERE saved = 1 ORDER BY updated_at DESC"):
        texts = db.rows("SELECT text FROM messages WHERE conversation_id = ? ORDER BY id", (c["id"],))
        out.append({"id": c["id"], "title": c["title"], "updated_at": c["updated_at"], "preview": " ".join(t["text"] for t in texts)[:2000]})
    return out


def add_message(cid: str, role: str, text: str, meta: dict[str, Any] | None = None) -> None:
    now = db.now_iso()
    db.execute(
        "INSERT INTO messages (role, text, meta, created_at, conversation_id) VALUES (?,?,?,?,?)",
        (role, text, json.dumps(meta, ensure_ascii=False) if meta else None, now, cid),
    )
    db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, cid))
