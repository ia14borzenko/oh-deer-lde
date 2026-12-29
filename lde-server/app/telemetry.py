"""Журнал действий на странице рецензента (телеметрия) — без личных данных и без содержимого.

Что пишется: события из закрытого списка EVENTS и только перечисленные у события поля простых типов
(числа, флаги, номера блоков и страниц, короткие коды). Всё остальное отбрасывается сервером — так
страница не может прислать ни текст документа (он зашифрован и серверу недоступен), ни имя, ни что-то
ещё. IP-адреса, браузер, устройство не записываются.

Связка событий: «браузер» — псевдоним сессии ссылки (первые знаки хеша cookie, который выдаётся при
открытии ссылки), «вкладка» — случайный номер, который страница выбирает при загрузке.
Читает журнал только владелец ссылки (Studio → «Ссылки и правки рецензентов» → «Журнал», lde share log).
"""
from __future__ import annotations

import json
import re
import time

MAX_PER_SHARE = 50_000          # событий на ссылку (старые вытесняются)
MAX_BATCH = 200                 # событий в одной посылке
KEEP_DAYS = 365                 # lde-server gc удаляет старше

# событие → разрешённые поля и их типы: i — целое, n — число, b — флаг, k — код (латиница/цифры/_-.:, ≤40),
# (код может начинаться с @: @title, @abbr, @bib — группы у рецензента)
# t — короткий служебный текст (ошибка, ≤160, одна строка), P — список целых (≤60)
EVENTS: dict[str, dict[str, str]] = {
    # страница рецензента
    "session_start": {"perms": "k", "pages": "i", "blocks": "i", "has_pdf": "b", "copy_ver": "i", "edits": "i",
                      "comments": "i", "replies": "i", "vw": "i", "vh": "i", "theme": "k", "load_ms": "i"},
    "load_fail": {"step": "k", "error": "t"},
    "name_dialog": {},
    "name_set": {"first": "b"},
    "help_open": {},
    "view": {"page": "i", "pages": "i"},
    "tab": {"tab": "k"},
    "zoom": {"z": "n"},
    "theme": {"theme": "k"},
    "pdf_open": {"ok": "b"},
    "search": {"chars": "i", "found": "i"},
    "element_open": {"uid": "k", "kind": "k", "editable": "b", "has_edit": "b", "how": "k"},
    "element_close": {"uid": "k", "kind": "k", "unsaved": "b", "sec": "i"},
    "edit_start": {"uid": "k", "kind": "k"},
    "edit_save": {"uid": "k", "kind": "k", "changed": "b", "edits": "i"},
    "edit_drop": {"uid": "k"},
    "edit_denied": {"uid": "k", "kind": "k"},
    "comment_dialog": {"uid": "k", "quote": "b", "edit": "b"},
    "comment_add": {"uid": "k", "quote": "b", "comments": "i"},
    "comment_edit": {"uid": "k"},
    "comment_delete": {"uid": "k", "comments": "i"},
    "comment_cancel": {"uid": "k"},
    "comment_empty": {"uid": "k"},
    "save_ok": {"ver": "i", "edits": "i", "comments": "i", "ms": "i", "kb": "i"},
    "save_fail": {"status": "i", "error": "t", "ver": "i"},
    "hidden": {"unsaved": "b"},
    "visible": {"away_sec": "i"},
    "leave": {"unsaved": "b", "sec": "i", "saving": "b"},
    "leave_prompt": {},
    "js_error": {"msg": "t", "src": "k", "line": "i", "col": "i"},
    "api_error": {"path": "k", "error": "t"},
    # сервер (страница их не присылает)
    "link_open": {"pin": "b"},
    "pin_fail": {},
    "page_load": {},
    "copy_put": {"ver": "i", "kb": "i"},
    "copy_conflict": {"have": "i", "want": "i"},
    "denied": {"why": "k"},
    "owner_read": {"what": "k"},
}
SERVER_ONLY = {"link_open", "pin_fail", "page_load", "copy_put", "copy_conflict", "denied", "owner_read"}

_KEY = re.compile(r"^[A-Za-z0-9_.:@\-]{1,40}$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
  id INTEGER PRIMARY KEY, share_id TEXT NOT NULL, t REAL NOT NULL, t_client REAL, src TEXT NOT NULL,
  sess TEXT, tab TEXT, seq INTEGER, ev TEXT NOT NULL, data TEXT);
CREATE INDEX IF NOT EXISTS telemetry_share ON telemetry (share_id, id);
"""


def _clean(ev: str, d) -> dict | None:
    spec = EVENTS.get(ev)
    if spec is None or not isinstance(d, (dict, type(None))):
        return None
    out = {}
    for k, v in (d or {}).items():
        typ = spec.get(k)
        if typ is None:
            continue
        if typ == "i" and isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e9:
            out[k] = int(v)
        elif typ == "n" and isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e9:
            out[k] = round(float(v), 3)
        elif typ == "b" and isinstance(v, bool):
            out[k] = v
        elif typ == "k" and isinstance(v, str) and _KEY.match(v):
            out[k] = v
        elif typ == "t" and isinstance(v, str):
            out[k] = re.sub(r"\s+", " ", v)[:160]
        elif typ == "P" and isinstance(v, list):
            out[k] = [int(x) for x in v[:60] if isinstance(x, int) and not isinstance(x, bool)]
    return out


def sess_tag(cookie_hash: bytes | None) -> str | None:
    return cookie_hash.hex()[:8] if cookie_hash else None


def record(db, share_id: str, ev: str, data: dict | None = None, sess: str | None = None, src: str = "server"):
    """Серверное событие."""
    d = _clean(ev, data)
    if d is None:
        return
    db.x("INSERT INTO telemetry (share_id, t, src, sess, ev, data) VALUES (?,?,?,?,?,?)",
         share_id, time.time(), src, sess, ev, json.dumps(d, ensure_ascii=False) if d else None)


def ingest(db, share_id: str, sess: str | None, body: dict) -> int:
    """Посылка событий со страницы рецензента. Возвращает число принятых."""
    tab = body.get("tab") if isinstance(body.get("tab"), str) and _KEY.match(body.get("tab")) else None
    rows = []
    now = time.time()
    for e in (body.get("events") or [])[:MAX_BATCH]:
        if not isinstance(e, dict):
            continue
        ev = e.get("ev")
        if not isinstance(ev, str) or ev in SERVER_ONLY:
            continue
        d = _clean(ev, e.get("d"))
        if d is None:
            continue
        tc = e.get("t")
        tc = float(tc) / 1000 if isinstance(tc, (int, float)) and not isinstance(tc, bool) and abs(tc / 1000 - now) < 7 * 86400 else None
        seq = e.get("seq") if isinstance(e.get("seq"), int) and not isinstance(e.get("seq"), bool) else None
        rows.append((share_id, now, tc, "page", sess, tab, seq, ev, json.dumps(d, ensure_ascii=False) if d else None))
    if rows:
        with db.tx() as c:
            c.executemany("INSERT INTO telemetry (share_id, t, t_client, src, sess, tab, seq, ev, data) VALUES (?,?,?,?,?,?,?,?,?)", rows)
            c.execute("DELETE FROM telemetry WHERE share_id = ? AND id <= (SELECT id FROM telemetry WHERE share_id = ? "
                      "ORDER BY id DESC LIMIT 1 OFFSET ?)", (share_id, share_id, MAX_PER_SHARE))
    return len(rows)


def events(db, share_id: str, after: int = 0, limit: int = 20_000) -> list[dict]:
    out = []
    for r in db.q("SELECT id, t, t_client, src, sess, tab, seq, ev, data FROM telemetry WHERE share_id = ? AND id > ? "
                  "ORDER BY id LIMIT ?", share_id, int(after), int(limit)):
        out.append({"id": r["id"], "t": r["t"], "t_client": r["t_client"], "src": r["src"], "sess": r["sess"],
                    "tab": r["tab"], "seq": r["seq"], "ev": r["ev"], "d": json.loads(r["data"]) if r["data"] else {}})
    return out


def gc(db) -> int:
    n = db.x("DELETE FROM telemetry WHERE t < ?", time.time() - KEEP_DAYS * 86400)
    n += db.x("DELETE FROM telemetry WHERE share_id NOT IN (SELECT id FROM shares)")
    return n
