"""Repository helpers for AI Store Analyst conversations, messages, rules & WhatsApp logs."""
import json
from datetime import datetime, timezone
from typing import List, Optional

from database import get_connection, release_connection


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Conversations & Messages ──────────────────────────────────

def create_conversation(title: str = "New Chat") -> dict:
    now = _utc_iso()
    clean_title = (title or "New Chat").strip()[:80]
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO ai_conversations (title, created_at, updated_at)
            VALUES (%s, %s, %s)
            RETURNING *
            """,
            (clean_title, now, now),
        )
        row = cur.fetchone()
        conn.commit()
        return dict(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def list_conversations(limit: int = 30) -> List[dict]:
    safe_limit = max(1, min(int(limit or 30), 100))
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT c.id, c.title, c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM ai_messages m WHERE m.conversation_id = c.id) AS message_count
            FROM ai_conversations c
            ORDER BY c.updated_at DESC, c.id DESC
            LIMIT %s
            """,
            (safe_limit,),
        )
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        release_connection(conn)


def get_conversation(conv_id: int) -> Optional[dict]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM ai_conversations WHERE id = %s", (int(conv_id),))
        row = cur.fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        release_connection(conn)


def get_conversation_messages(conv_id: int, limit: int = 40) -> List[dict]:
    safe_limit = max(1, min(int(limit or 40), 200))
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM (
                SELECT id, conversation_id, role, content, tool_trace_json, created_at
                FROM ai_messages
                WHERE conversation_id = %s
                ORDER BY id DESC
                LIMIT %s
            ) sub
            ORDER BY id ASC
            """,
            (int(conv_id), safe_limit),
        )
        out = []
        for r in cur.fetchall():
            d = dict(r)
            try:
                d["tool_trace"] = json.loads(d.pop("tool_trace_json", "[]") or "[]")
            except Exception:
                d["tool_trace"] = []
            out.append(d)
        return out
    except Exception:
        return []
    finally:
        release_connection(conn)


def append_ai_message(
    conv_id: int,
    role: str,
    content: str,
    tool_trace: Optional[list] = None,
    update_title: Optional[str] = None,
) -> dict:
    now = _utc_iso()
    trace_str = json.dumps(tool_trace or [])[:16000]
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO ai_messages (conversation_id, role, content, tool_trace_json, created_at)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, conversation_id, role, content, created_at
            """,
            (int(conv_id), role[:16], str(content or "")[:12000], trace_str, now),
        )
        row = dict(cur.fetchone())
        row["tool_trace"] = tool_trace or []
        if update_title:
            cur.execute(
                "UPDATE ai_conversations SET title = %s, updated_at = %s WHERE id = %s",
                (update_title.strip()[:80], now, int(conv_id)),
            )
        else:
            cur.execute(
                "UPDATE ai_conversations SET updated_at = %s WHERE id = %s",
                (now, int(conv_id)),
            )
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def delete_conversation(conv_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM ai_conversations WHERE id = %s", (int(conv_id),))
        ok = cur.rowcount > 0
        conn.commit()
        return ok
    except Exception:
        conn.rollback()
        return False
    finally:
        release_connection(conn)


# ── Durable Store Rules / Memory ──────────────────────────────

def list_store_rules(limit: int = 50) -> List[dict]:
    safe_limit = max(1, min(int(limit or 50), 100))
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, rule_text, created_at FROM ai_store_rules ORDER BY id DESC LIMIT %s", (safe_limit,))
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        release_connection(conn)


def add_store_rule(rule_text: str) -> dict:
    clean = str(rule_text or "").strip()[:300]
    if not clean:
        raise ValueError("Rule text cannot be empty")
    now = _utc_iso()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO ai_store_rules (rule_text, created_at) VALUES (%s, %s) RETURNING id, rule_text, created_at",
            (clean, now),
        )
        row = dict(cur.fetchone())
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def delete_store_rule(rule_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM ai_store_rules WHERE id = %s", (int(rule_id),))
        ok = cur.rowcount > 0
        conn.commit()
        return ok
    except Exception:
        conn.rollback()
        return False
    finally:
        release_connection(conn)


# ── Recent WhatsApp Logs (read-only for AI Analyst) ───────────

def get_recent_whatsapp_logs(limit: int = 15) -> List[dict]:
    safe_limit = max(1, min(int(limit or 15), 50))
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, direction, phone, event_type, status, detail, created_at
            FROM whatsapp_message_log
            ORDER BY id DESC
            LIMIT %s
            """,
            (safe_limit,),
        )
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        release_connection(conn)
