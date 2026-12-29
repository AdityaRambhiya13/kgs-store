"""Repository helpers for Google/Email auth, phone verification codes, and WhatsApp logs."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from database import get_connection, release_connection


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_customer_by_google_sub(google_sub: str) -> Optional[dict]:
    if not google_sub:
        return None
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM customers WHERE google_sub = %s LIMIT 1", (google_sub,))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)


def get_customer_by_email_ci(email: str) -> Optional[dict]:
    if not email:
        return None
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM customers WHERE LOWER(email) = LOWER(%s) LIMIT 1", (email.strip(),))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)


def upsert_email_customer(
    email: str,
    name: str,
    auth_provider: str = "google",
    google_sub: Optional[str] = None,
) -> dict:
    """Find existing customer by Google sub / email, or create a new email-verified account."""
    clean_email = email.strip().lower()
    existing = get_customer_by_google_sub(google_sub) if google_sub else None
    if not existing:
        existing = get_customer_by_email_ci(clean_email)

    now_str = _utc_now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        cur = conn.cursor()
        if existing:
            cur.execute(
                """
                UPDATE customers
                SET email = %s,
                    email_verified = TRUE,
                    google_sub = COALESCE(google_sub, %s),
                    name = COALESCE(NULLIF(name, ''), %s),
                    auth_provider = CASE WHEN auth_provider = 'pin' THEN %s ELSE COALESCE(auth_provider, %s) END
                WHERE phone = %s
                RETURNING *
                """,
                (clean_email, google_sub, name, auth_provider, auth_provider, existing["phone"]),
            )
            row = cur.fetchone()
            conn.commit()
            return dict(row)

        # Temporary synthetic account key until customer verifies their real 10-digit WhatsApp number.
        import secrets
        temp_phone = f"email_{secrets.token_hex(6)}"
        cur.execute(
            """
            INSERT INTO customers
                (phone, name, email, created_at, cancel_timestamps, email_verified, phone_verified, google_sub, auth_provider, whatsapp_opt_in, token_version)
            VALUES
                (%s, %s, %s, %s, '[]', TRUE, FALSE, %s, %s, TRUE, 0)
            RETURNING *
            """,
            (temp_phone, name[:60], clean_email, now_str, google_sub, auth_provider),
        )
        row = cur.fetchone()
        conn.commit()
        return dict(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def bind_verified_phone(account_key: str, real_phone: str) -> Optional[dict]:
    """Mark a customer's real 10-digit Indian phone as verified.

    Safely rejects binding a phone that already belongs to another verified customer account.
    If account_key is a temporary `email_*` key, re-keys the account atomically to real_phone
    and migrates orders/favorites/lists in the same transaction.
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM customers WHERE phone = %s FOR UPDATE", (account_key,))
        acct = cur.fetchone()
        if not acct:
            return None

        if account_key == real_phone:
            cur.execute(
                "UPDATE customers SET phone_verified = TRUE WHERE phone = %s RETURNING *",
                (real_phone,),
            )
            row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

        # Check conflict with any existing account holding real_phone
        cur.execute("SELECT * FROM customers WHERE phone = %s FOR UPDATE", (real_phone,))
        conflict = cur.fetchone()
        if conflict:
            raise ValueError("This phone number is already linked to another account. Please log in with that account.")

        if account_key.startswith("email_"):
            # Promote temp email_* key to the verified 10-digit phone cleanly
            cur.execute(
                """
                INSERT INTO customers
                    (phone, name, email, address, created_at, cancel_timestamps, pin_hash,
                     security_question, security_answer_hash, token_version, email_verified,
                     phone_verified, google_sub, auth_provider, whatsapp_opt_in)
                VALUES
                    (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s, %s)
                RETURNING *
                """,
                (
                    real_phone, acct.get("name"), acct.get("email"), acct.get("address"),
                    acct.get("created_at"), acct.get("cancel_timestamps") or "[]", acct.get("pin_hash"),
                    acct.get("security_question"), acct.get("security_answer_hash"),
                    int(acct.get("token_version") or 0), bool(acct.get("email_verified")),
                    acct.get("google_sub"), acct.get("auth_provider") or "google",
                    bool(acct.get("whatsapp_opt_in", True)),
                ),
            )
            new_row = cur.fetchone()
            cur.execute("UPDATE orders SET phone = %s WHERE phone = %s", (real_phone, account_key))
            cur.execute("UPDATE customer_favorites SET phone = %s WHERE phone = %s", (real_phone, account_key))
            cur.execute("UPDATE shopping_lists SET phone = %s WHERE phone = %s", (real_phone, account_key))
            cur.execute("DELETE FROM customers WHERE phone = %s", (account_key,))
            conn.commit()
            return dict(new_row)

        cur.execute(
            "UPDATE customers SET phone_verified = TRUE WHERE phone = %s RETURNING *",
            (account_key,),
        )
        row = cur.fetchone()
        conn.commit()
        return dict(row) if row else None
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def set_whatsapp_opt_in(phone: str, opt_in: bool) -> bool:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE customers SET whatsapp_opt_in = %s WHERE phone = %s", (bool(opt_in), phone))
        ok = cur.rowcount > 0
        conn.commit()
        return ok
    except Exception:
        conn.rollback()
        return False
    finally:
        release_connection(conn)


# ── Verification codes (Email OTP / WhatsApp OTP / WhatsApp tap-to-verify) ───

def create_verification_code(
    purpose: str,
    target: str,
    code_hash: str,
    account_key: Optional[str] = None,
    link_token: Optional[str] = None,
    ttl_minutes: int = 5,
) -> int:
    now = _utc_now()
    expires = now + timedelta(minutes=ttl_minutes)
    conn = get_connection()
    try:
        cur = conn.cursor()
        # Invalidate previous active codes for the same (purpose, target)
        cur.execute(
            "UPDATE verification_codes SET consumed_at = %s WHERE purpose = %s AND target = %s AND consumed_at IS NULL",
            (now.isoformat(), purpose, target.lower()),
        )
        cur.execute(
            """
            INSERT INTO verification_codes
                (purpose, target, account_key, code_hash, link_token, attempts, expires_at, created_at)
            VALUES (%s, %s, %s, %s, %s, 0, %s, %s)
            RETURNING id
            """,
            (purpose, target.lower(), account_key, code_hash, link_token, expires.isoformat(), now.isoformat()),
        )
        cid = cur.fetchone()["id"]
        conn.commit()
        return int(cid)
    except Exception:
        conn.rollback()
        raise
    finally:
        release_connection(conn)


def get_active_verification_code(purpose: str, target: str) -> Optional[dict]:
    now_iso = _utc_now().isoformat()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM verification_codes
            WHERE purpose = %s AND target = %s AND consumed_at IS NULL AND expires_at > %s
            ORDER BY id DESC LIMIT 1
            """,
            (purpose, target.lower(), now_iso),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)


def get_active_verification_by_link_token(link_token: str) -> Optional[dict]:
    now_iso = _utc_now().isoformat()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM verification_codes
            WHERE link_token = %s AND consumed_at IS NULL AND expires_at > %s
            ORDER BY id DESC LIMIT 1
            """,
            (link_token.strip().upper(), now_iso),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)


def increment_verification_attempts(code_id: int) -> int:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE verification_codes SET attempts = attempts + 1 WHERE id = %s RETURNING attempts",
            (int(code_id),),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row["attempts"]) if row else 0
    except Exception:
        conn.rollback()
        return 0
    finally:
        release_connection(conn)


def consume_verification_code(code_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE verification_codes SET consumed_at = %s WHERE id = %s AND consumed_at IS NULL",
            (_utc_now().isoformat(), int(code_id)),
        )
        ok = cur.rowcount > 0
        conn.commit()
        return ok
    except Exception:
        conn.rollback()
        return False
    finally:
        release_connection(conn)


# ── Webhook deduplication & WhatsApp audit log ───────────────────────────────

def claim_webhook_message_id(message_id: str) -> bool:
    """Atomically claim a WhatsApp webhook message ID (returns False if already processed)."""
    if not message_id:
        return True
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO whatsapp_webhook_dedup (message_id, received_at) VALUES (%s, %s) ON CONFLICT (message_id) DO NOTHING",
            (message_id[:200], _utc_now().isoformat()),
        )
        claimed = cur.rowcount > 0
        conn.commit()
        return claimed
    except Exception as exc:
        import logging
        logging.getLogger("kgs.whatsapp").warning(f"Webhook dedup claim failed for {message_id[:40]}: {exc}")
        conn.rollback()
        return False
    finally:
        release_connection(conn)


def log_whatsapp_message(direction: str, phone: str, event_type: str, status: str, detail: str = "") -> None:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO whatsapp_message_log (direction, phone, event_type, status, detail, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (direction[:16], (phone or "")[-4:].rjust(10, "*") if phone else "", event_type[:40], status[:20], detail[:300], _utc_now().isoformat()),
        )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        release_connection(conn)


def get_whatsapp_stats() -> dict:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) AS c FROM customers WHERE phone_verified = TRUE")
        verified_phones = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute("SELECT COUNT(*) AS c FROM customers WHERE email_verified = TRUE")
        verified_emails = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute("SELECT COUNT(*) AS c FROM customers WHERE whatsapp_opt_in = TRUE AND phone NOT LIKE 'email_%'")
        opted_in = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute("SELECT status, COUNT(*) AS c FROM whatsapp_message_log GROUP BY status")
        msg_counts = {r["status"]: int(r["c"]) for r in cur.fetchall()}
        return {
            "verified_phones": verified_phones,
            "verified_emails": verified_emails,
            "opted_in_customers": opted_in,
            "message_counts": msg_counts,
        }
    except Exception:
        return {"verified_phones": 0, "verified_emails": 0, "opted_in_customers": 0, "message_counts": {}}
    finally:
        release_connection(conn)
