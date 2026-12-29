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


def _safe_trace_json(tool_trace: Optional[list], max_bytes: int = 16000) -> str:
    """Serialize tool_trace without ever slicing JSON mid-string."""
    items = list(tool_trace or [])
    encoded = json.dumps(items)
    while len(encoded) > max_bytes and items:
        items.pop()
        encoded = json.dumps(items)
    return encoded if len(encoded) <= max_bytes else "[]"


def append_ai_message(
    conv_id: int,
    role: str,
    content: str,
    tool_trace: Optional[list] = None,
    update_title: Optional[str] = None,
) -> dict:
    now = _utc_iso()
    trace_str = _safe_trace_json(tool_trace)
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


# ── Admin-Approved Action Proposals (Human-in-the-Loop) ───────

def create_proposal(action_type: str, title: str, reason: str, payload: dict, preview: dict) -> dict:
    now = _utc_iso()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO ai_proposals (action_type, title, reason, payload_json, preview_json, status, result_json, created_at)
            VALUES (%s, %s, %s, %s, %s, 'pending', '{}', %s)
            RETURNING *
            """,
            (
                str(action_type)[:40],
                str(title)[:120],
                str(reason or "")[:400],
                json.dumps(payload),
                json.dumps(preview),
                now,
            ),
        )
        row = _inflate_proposal(cur.fetchone())
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def _inflate_proposal(row) -> dict:
    d = dict(row)
    for src, dst in (("payload_json", "payload"), ("preview_json", "preview"), ("result_json", "result")):
        try:
            d[dst] = json.loads(d.pop(src, "{}") or "{}")
        except Exception:
            d[dst] = {}
    return d


def list_proposals(status: Optional[str] = None, limit: int = 30) -> List[dict]:
    safe_limit = max(1, min(int(limit or 30), 100))
    conn = get_connection()
    try:
        cur = conn.cursor()
        if status:
            cur.execute(
                "SELECT * FROM ai_proposals WHERE status = %s ORDER BY id DESC LIMIT %s",
                (status.strip().lower(), safe_limit),
            )
        else:
            cur.execute("SELECT * FROM ai_proposals ORDER BY id DESC LIMIT %s", (safe_limit,))
        return [_inflate_proposal(r) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        release_connection(conn)


def get_proposal(proposal_id: int) -> Optional[dict]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM ai_proposals WHERE id = %s", (int(proposal_id),))
        row = cur.fetchone()
        return _inflate_proposal(row) if row else None
    except Exception:
        return None
    finally:
        release_connection(conn)


def claim_proposal(proposal_id: int) -> Optional[dict]:
    """Atomically transition a pending proposal to 'executing' so concurrent approves cannot double-run."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE ai_proposals
            SET status = 'executing'
            WHERE id = %s AND status = 'pending'
            RETURNING *
            """,
            (int(proposal_id),),
        )
        row = cur.fetchone()
        conn.commit()
        return _inflate_proposal(row) if row else None
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def resolve_proposal(
    proposal_id: int,
    new_status: str,
    result: Optional[dict] = None,
    allowed_statuses: tuple = ("pending", "executing"),
) -> Optional[dict]:
    """Atomically transition a proposal to executed/rejected/failed (idempotent guard)."""
    now = _utc_iso()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE ai_proposals
            SET status = %s, result_json = %s, decided_at = %s
            WHERE id = %s AND status = ANY(%s)
            RETURNING *
            """,
            (new_status[:20], json.dumps(result or {}), now, int(proposal_id), list(allowed_statuses)),
        )
        row = cur.fetchone()
        conn.commit()
        return _inflate_proposal(row) if row else None
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


# ── Growth Experiments Tracker ────────────────────────────────

def create_growth_experiment(
    title: str,
    hypothesis: str,
    metric_name: str,
    baseline_value: str = "",
    target_value: str = "",
    source_citation: str = "",
) -> dict:
    now = _utc_iso()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO ai_growth_experiments
                (title, hypothesis, metric_name, baseline_value, target_value, source_citation, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, 'planned', %s)
            RETURNING *
            """,
            (
                str(title)[:120],
                str(hypothesis)[:500],
                str(metric_name)[:80],
                str(baseline_value or "")[:80],
                str(target_value or "")[:80],
                str(source_citation or "")[:300],
                now,
            ),
        )
        row = dict(cur.fetchone())
        conn.commit()
        return row
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def list_growth_experiments(limit: int = 30) -> List[dict]:
    safe_limit = max(1, min(int(limit or 30), 100))
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM ai_growth_experiments ORDER BY id DESC LIMIT %s", (safe_limit,))
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        release_connection(conn)


def get_high_attempt_verifications(min_attempts: int = 3, limit: int = 20) -> List[dict]:
    """Detect possible OTP brute-force bursts from verification_codes."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, purpose, target, attempts, created_at, consumed_at
            FROM verification_codes
            WHERE attempts >= %s
            ORDER BY id DESC
            LIMIT %s
            """,
            (int(min_attempts), max(1, min(int(limit or 20), 50))),
        )
        out = []
        for r in cur.fetchall():
            d = dict(r)
            t = str(d.get("target") or "")
            d["target"] = f"***{t[-4:]}" if len(t) > 4 else t
            out.append(d)
        return out
    except Exception:
        return []
    finally:
        release_connection(conn)
