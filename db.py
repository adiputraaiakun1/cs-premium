import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import config

# =====================================================================
# PENYIMPANAN TANPA MONGODB:
# 1. Utama: SQLite lokal bawaan Python (zero-config, cepat, WAL mode).
# 2. Opsional: Sinkron permanen ke MySQL hosting via web_bridge/cs_api.php
#    (aktif otomatis jika REMOTE_API_URL & REMOTE_API_KEY diisi di Render).
# =====================================================================
_db_lock = threading.RLock()
_conn = None
_active_path = None

# max_workers=1 menjaga urutan update ke MySQL tetap berurutan (anti race condition!)
_remote_exec = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cs-mysql-sync")


def remote_enabled() -> bool:
    return bool(config.REMOTE_API_URL and config.REMOTE_API_KEY)


def get_mode_label() -> str:
    return "sqlite+mysql" if remote_enabled() else "sqlite-local"


def _remote_post(action: str, payload: dict, timeout: int = 12):
    if not remote_enabled():
        return None
    sep = "&" if "?" in config.REMOTE_API_URL else "?"
    url = f"{config.REMOTE_API_URL}{sep}action={action}"
    headers = {
        "Content-Type": "application/json",
        "X-Bot-Api-Key": config.REMOTE_API_KEY,
    }
    resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("error", "Remote API error"))
    return data


def _sync_remote_async(action: str, payload: dict):
    if not remote_enabled():
        return

    def _run():
        try:
            _remote_post(action, payload)
        except Exception as err:
            print(f"[REMOTE WARN] {action}: {type(err).__name__}: {err}")

    _remote_exec.submit(_run)


def _get_conn() -> sqlite3.Connection:
    global _conn, _active_path
    with _db_lock:
        target = config.STATE_DB_PATH
        if _conn is not None and _active_path == target:
            return _conn
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
        parent = os.path.dirname(os.path.abspath(target))
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(target, timeout=15.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_states (
                user_id INTEGER PRIMARY KEY,
                data_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        conn.commit()
        _conn = conn
        _active_path = target
        return _conn


def close_db():
    global _conn, _active_path
    with _db_lock:
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
            _conn = None
            _active_path = None


def _upsert_local_only(user_id: int, doc: dict, updated_at: int = None):
    ts = int(updated_at or time.time())
    payload = dict(doc)
    payload["user_id"] = int(user_id)
    raw = json.dumps(payload, ensure_ascii=False)
    with _db_lock:
        conn = _get_conn()
        conn.execute(
            """
            INSERT INTO user_states (user_id, data_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (int(user_id), raw, ts),
        )
        conn.commit()


def init_db() -> bool:
    """Inisialisasi SQLite dan (jika aktif) tarik state permanen dari MySQL."""
    try:
        _get_conn()
    except Exception as err:
        print(f"[DB ERR] Gagal init SQLite ({config.STATE_DB_PATH}): {err}")
        return False

    if remote_enabled():
        try:
            data = _remote_post("load_all", {"bot_id": config.BOT_ID}, timeout=15)
            users = data.get("users") if isinstance(data, dict) else None
            if isinstance(users, list):
                now_ts = int(time.time())
                for doc in users:
                    if isinstance(doc, dict) and doc.get("user_id") is not None:
                        _upsert_local_only(int(doc["user_id"]), doc, now_ts)
                print(f"[DB REMOTE] Sinkron MySQL OK: {len(users)} user dimuat ke SQLite.")
        except Exception as err:
            print(f"[REMOTE WARN] Gagal load_all MySQL (lanjut pakai SQLite lokal): {err}")

    stats = get_stats()
    print(
        f"[DB] Mode={get_mode_label()} file={config.STATE_DB_PATH} "
        f"total={stats['total']} paid={stats['paid']}"
    )
    return True


def find_user(user_id: int):
    uid = int(user_id)
    with _db_lock:
        conn = _get_conn()
        row = conn.execute(
            "SELECT data_json FROM user_states WHERE user_id = ?",
            (uid,),
        ).fetchone()
    if row:
        try:
            return json.loads(row[0])
        except Exception:
            return None

    # Jika tidak ada di SQLite lokal & MySQL aktif, cek sekali ke MySQL
    if remote_enabled():
        try:
            data = _remote_post("get_user", {"bot_id": config.BOT_ID, "user_id": uid}, timeout=8)
            doc = data.get("user") if isinstance(data, dict) else None
            if isinstance(doc, dict) and doc.get("user_id") is not None:
                _upsert_local_only(uid, doc)
                return doc
        except Exception as err:
            print(f"[REMOTE WARN] get_user({uid}): {err}")
    return None


def update_user(user_id: int, fields: dict, upsert: bool = False):
    uid = int(user_id)
    with _db_lock:
        conn = _get_conn()
        row = conn.execute(
            "SELECT data_json FROM user_states WHERE user_id = ?",
            (uid,),
        ).fetchone()
        if row:
            try:
                doc = json.loads(row[0])
            except Exception:
                doc = {"user_id": uid}
        else:
            if not upsert:
                return None
            doc = {"user_id": uid}

        doc.update(fields)
        doc["user_id"] = uid
        raw = json.dumps(doc, ensure_ascii=False)
        now_ts = int(time.time())
        conn.execute(
            """
            INSERT INTO user_states (user_id, data_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (uid, raw, now_ts),
        )
        conn.commit()

    # Sinkron penuh ke MySQL secara berurutan jika REMOTE_API_URL aktif
    _sync_remote_async(
        "upsert_user",
        {"bot_id": config.BOT_ID, "user_id": uid, "data": doc, "updated_at": now_ts},
    )
    return doc


def export_all() -> list:
    with _db_lock:
        conn = _get_conn()
        rows = conn.execute("SELECT user_id, data_json FROM user_states ORDER BY user_id ASC").fetchall()
    result = []
    for uid, raw in rows:
        try:
            doc = json.loads(raw)
            if isinstance(doc, dict):
                doc["user_id"] = int(uid)
                result.append(doc)
        except Exception:
            continue
    return result


def import_all(users_list: list) -> int:
    count = 0
    valid_docs = []
    now_ts = int(time.time())
    for item in users_list:
        if not isinstance(item, dict) or item.get("user_id") is None:
            continue
        try:
            uid = int(item["user_id"])
        except (TypeError, ValueError):
            continue
        doc = dict(item)
        doc["user_id"] = uid
        _upsert_local_only(uid, doc, now_ts)
        valid_docs.append(doc)
        count += 1

    if valid_docs and remote_enabled():
        _sync_remote_async(
            "bulk_upsert",
            {"bot_id": config.BOT_ID, "users": valid_docs, "updated_at": now_ts},
        )
    return count


def get_stats() -> dict:
    users = export_all()
    paid = sum(1 for u in users if u.get("step") in config.PAID_STEPS)
    waiting = sum(1 for u in users if u.get("step") == "nunggu_transfer")
    vip_aktif = sum(1 for u in users if u.get("step") == "vip_aktif")
    return {
        "total": len(users),
        "waiting": waiting,
        "paid": paid,
        "vip_aktif": vip_aktif,
    }
