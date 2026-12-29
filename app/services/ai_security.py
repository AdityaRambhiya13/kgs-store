"""Live Runtime Security, Config Hygiene & Fraud Anomaly Sentinel.

Security rule: NEVER return or log any secret values (keys, tokens, passwords).
Only inspect presence, length/strength, and behavioral database anomalies.
"""
import os
from collections import Counter
from typing import List

from database import get_all_orders, get_all_products, get_jarvis_logs
from db_ai_agent import get_high_attempt_verifications, get_recent_whatsapp_logs
from services.phone_validation import is_junk_phone
from services.whatsapp import get_whatsapp_config


def _finding(severity: str, category: str, title: str, evidence: str, recommendation: str) -> dict:
    return {
        "severity": severity,
        "category": category,
        "title": title,
        "evidence": evidence,
        "recommendation": recommendation,
    }


def run_security_audit() -> dict:
    """Scan runtime configuration posture and database fraud/hack anomalies."""
    findings: List[dict] = []

    # 1. Runtime configuration checks (never expose values!)
    secret_key = os.getenv("SECRET_KEY", "")
    if not secret_key or len(secret_key) < 32:
        findings.append(_finding(
            "CRITICAL", "config", "Weak or missing SECRET_KEY",
            f"Length={len(secret_key)} (recommended >= 32 chars).",
            "Generate a 32+ byte random SECRET_KEY in Railway Variables.",
        ))

    admin_pw = os.getenv("ADMIN_PASSWORD", "")
    if not admin_pw or len(admin_pw) < 12:
        findings.append(_finding(
            "HIGH", "config", "Short or missing ADMIN_PASSWORD",
            f"Length={len(admin_pw)} (recommended >= 12 chars).",
            "Use a strong 16+ char random ADMIN_PASSWORD in Railway.",
        ))

    cors_raw = os.getenv("ALLOWED_ORIGINS") or os.getenv("CORS_ORIGINS") or ""
    if "*" in cors_raw:
        findings.append(_finding(
            "HIGH", "config", "Wildcard CORS origin detected",
            "CORS configuration contains '*'.",
            "Restrict CORS origins to exact production domains (e.g. https://www.ketanstores.in).",
        ))

    wa = get_whatsapp_config()
    if wa["enabled"] and not wa["app_secret"]:
        findings.append(_finding(
            "MEDIUM", "config", "WhatsApp webhook signature secret unset",
            "WHATSAPP_APP_SECRET is empty while WhatsApp API is enabled.",
            "Set WHATSAPP_APP_SECRET once inbound webhooks are active so forged webhooks are rejected.",
        ))
    if wa["enabled"] and not wa["tpl_admin_new_order"]:
        findings.append(_finding(
            "LOW", "reliability", "Owner WhatsApp alert template not configured",
            "WHATSAPP_TPL_ADMIN_NEW_ORDER is empty; alerts fall back to plain text (blocked after 24h).",
            "Set WHATSAPP_TPL_ADMIN_NEW_ORDER once Meta approves kgs_admin_new_order.",
        ))

    if os.getenv("REQUIRE_VERIFIED_PHONE", "false").lower() != "true":
        findings.append(_finding(
            "LOW", "fraud_prevention", "Verified phone gate is currently OFF",
            "REQUIRE_VERIFIED_PHONE is not 'true'.",
            "Enable after testing your WhatsApp verification flow to stop fake numbers on checkout.",
        ))

    # 2. Live Database Fraud & Abuse Anomalies
    orders = get_all_orders()
    products = get_all_products()

    cancel_by_phone = Counter()
    junk_phone_orders = []
    pending_upi = []
    dup_utr_counter = Counter()
    for o in orders:
        phone = str(o.get("phone") or "")
        if phone and not phone.startswith("email_") and is_junk_phone(phone):
            junk_phone_orders.append(o.get("token"))
        if str(o.get("status") or "").lower() == "cancelled" and phone:
            cancel_by_phone[phone] += 1
        if str(o.get("payment_method") or "").lower() == "upi" and str(o.get("payment_status") or "").lower() in ("pending", "pending_verification"):
            pending_upi.append(o.get("token"))
        utr = str(o.get("payment_ref") or "").strip()
        if utr:
            dup_utr_counter[utr] += 1

    heavy_cancellers = [(p, c) for p, c in cancel_by_phone.items() if c >= 3]
    if heavy_cancellers:
        sample = ", ".join(f"***{p[-4:]} ({c}x)" for p, c in heavy_cancellers[:5])
        findings.append(_finding(
            "MEDIUM", "fraud", "Repeat order cancellation pattern",
            f"{len(heavy_cancellers)} phone(s) cancelled >=3 orders: {sample}",
            "Review these accounts for abuse or delivery friction.",
        ))

    dup_utrs = [(u, c) for u, c in dup_utr_counter.items() if c > 1]
    if dup_utrs:
        findings.append(_finding(
            "HIGH", "fraud", "Duplicate UPI UTR reference detected",
            f"{len(dup_utrs)} UTR value(s) appear on multiple orders.",
            "Verify bank settlement before packing any duplicate-UTR order.",
        ))

    if junk_phone_orders:
        findings.append(_finding(
            "MEDIUM", "fraud", "Orders linked to suspicious/placeholder phones",
            f"Found {len(junk_phone_orders)} order(s): tokens {junk_phone_orders[:8]}",
            "Confirm these orders by call/WhatsApp before dispatch and enable REQUIRE_VERIFIED_PHONE.",
        ))

    if len(pending_upi) >= 5:
        findings.append(_finding(
            "LOW", "ops", "Pending UPI verification backlog",
            f"{len(pending_upi)} UPI order(s) awaiting verification.",
            "Check bank statement and approve/reject pending UTRs in Admin → Orders.",
        ))

    # 3. Catalog pricing anomalies (possible typo or tampering)
    bad_prices = []
    steep_discounts = []
    for p in products:
        price = float(p.get("price") or 0)
        mrp = float(p.get("mrp") or 0)
        if price <= 0:
            bad_prices.append(f"#{p.get('id')} {p.get('name')} (Rs.{price})")
        elif mrp > 0 and price < mrp * 0.4:
            pct = round((1 - price / mrp) * 100)
            steep_discounts.append(f"#{p.get('id')} {p.get('name')} ({pct}% off)")
    if bad_prices:
        findings.append(_finding(
            "HIGH", "catalog_integrity", "Zero or negative product prices found",
            f"{len(bad_prices)} item(s): {', '.join(bad_prices[:5])}",
            "Fix or hide immediately to prevent zero-rupee checkouts.",
        ))
    if steep_discounts:
        findings.append(_finding(
            "MEDIUM", "catalog_integrity", "Unusually steep discounts (>60% off MRP)",
            f"{len(steep_discounts)} item(s): {', '.join(steep_discounts[:5])}",
            "Double-check these aren't accidental decimal typos.",
        ))

    # 4. OTP brute-force burst detection
    brute_rows = get_high_attempt_verifications(min_attempts=4, limit=10)
    if brute_rows:
        findings.append(_finding(
            "MEDIUM", "auth_security", "High verification-code retry attempts",
            f"{len(brute_rows)} code(s) hit >=4 failed attempts.",
            "Monitor for automated OTP guessing; rate limiting is active.",
        ))

    # 5. Delivery & Jarvis anomaly check
    wa_logs = get_recent_whatsapp_logs(limit=25)
    wa_failed = [w for w in wa_logs if w.get("status") == "failed"]
    if len(wa_failed) >= 3:
        findings.append(_finding(
            "LOW", "reliability", "Recent WhatsApp send failures",
            f"{len(wa_failed)} failed in last {len(wa_logs)} attempts.",
            "Inspect WhatsApp logs (usually outside 24h window or missing Meta template).",
        ))

    reverted = [j for j in get_jarvis_logs(limit=20) if j.get("status") == "reverted"]
    if len(reverted) >= 3:
        findings.append(_finding(
            "LOW", "ops", "Frequent reverted AI/Jarvis actions",
            f"{len(reverted)} reverted in last 20 Jarvis logs.",
            "Turn on 'Preview first' mode in K Ops to prevent unintended edits.",
        ))

    sev_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    findings.sort(key=lambda f: sev_rank.get(f["severity"], 9))

    counts = Counter(f["severity"] for f in findings)
    score = max(0, 100 - counts["CRITICAL"] * 30 - counts["HIGH"] * 15 - counts["MEDIUM"] * 7 - counts["LOW"] * 2)

    return {
        "security_score": score,
        "summary_counts": {
            "CRITICAL": counts["CRITICAL"],
            "HIGH": counts["HIGH"],
            "MEDIUM": counts["MEDIUM"],
            "LOW": counts["LOW"],
        },
        "orders_scanned": len(orders),
        "products_scanned": len(products),
        "findings": findings,
        "note": "Runtime checks only. Run GitHub Actions (pip-audit, npm audit, Semgrep) for source-code CVE scanning.",
    }
