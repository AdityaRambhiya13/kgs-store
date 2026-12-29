"""WhatsApp webhook router (Meta Cloud API + MBG Card BSP) & admin WhatsApp controls."""
import asyncio
import hmac
import os
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from database import get_all_products, get_orders_by_phone, get_smart_reorder_reminders
from db_auth_whatsapp import (
    bind_verified_phone,
    claim_webhook_message_id,
    consume_verification_code,
    get_active_verification_by_link_token,
    get_whatsapp_stats,
    log_whatsapp_message,
    set_whatsapp_opt_in,
)
from jarvis import match_grocery_list
from services.phone_validation import is_junk_phone
from services.whatsapp import (
    dispatch_whatsapp_bg,
    get_whatsapp_config,
    list_provider_templates,
    notify_admin_new_order,
    parse_incoming_webhook,
    send_text,
    verify_webhook_signature,
)


def _handle_incoming_message(sender: str, text: str) -> None:
    """Process one normalized incoming WhatsApp message (runs in worker thread)."""
    log_whatsapp_message("inbound", sender, "incoming", "received", text[:200])
    upper = text.strip().upper()

    # 1. Opt-out / opt-in compliance (protects Meta quality score)
    if upper in ("STOP", "UNSUBSCRIBE", "STOP OFFERS"):
        set_whatsapp_opt_in(sender, False)
        send_text(sender, "You are unsubscribed from promotional WhatsApp updates. Order alerts remain active. Reply START anytime.", "opt_out")
        return
    if upper in ("START", "SUBSCRIBE"):
        set_whatsapp_opt_in(sender, True)
        send_text(sender, "Welcome back! WhatsApp updates from Ketan General Stores are enabled again.", "opt_in")
        return

    # 2. Zero-cost incoming phone verification (VERIFY-XXXXXX)
    match = re.search(r"\b(VERIFY-[2-9A-HJ-NP-Z]{6})\b", upper)
    if match:
        token_code = match.group(1)
        rec = get_active_verification_by_link_token(token_code)
        if not rec:
            send_text(sender, "This verification code has expired. Please request a fresh code on Ketan Stores checkout.", "verify_expired")
            return
        if is_junk_phone(sender):
            send_text(sender, "Could not verify this number. Please use a valid Indian WhatsApp number.", "verify_failed")
            return
        if rec.get("target") and rec["target"] != sender:
            send_text(sender, f"Please enter the same WhatsApp number ({sender}) on the website and try again.", "verify_mismatch")
            return
        try:
            updated = bind_verified_phone(rec["account_key"], sender)
            if not updated:
                send_text(sender, "Could not find your account to verify. Please log in again and retry.", "verify_failed")
                return
            consume_verification_code(rec["id"])
            send_text(sender, "Phone verified successfully! Return to Ketan General Stores to complete your order.", "verify_ok")
        except ValueError as err:
            send_text(sender, str(err), "verify_conflict")
        return

    # 3. Quick order status lookup
    site_url = os.getenv("PUBLIC_SITE_URL", "https://ketanstores.in").rstrip("/")
    if upper in ("ORDER", "STATUS", "TRACK", "MY ORDER"):
        orders = get_orders_by_phone(sender)
        if not orders:
            send_text(sender, f"No orders found for this WhatsApp number yet. Browse fresh groceries at {site_url}", "status_empty")
            return
        o = orders[0]
        send_text(
            sender,
            f"Latest Order #{o['token']}\nStatus: {o['status']}\nTotal: Rs.{float(o['total']):.0f}\nTrack: {site_url}/status/{o['token']}",
            "status_reply",
        )
        return

    # 4. Help command
    if upper in ("HI", "HELLO", "HELP", "NAMASTE"):
        send_text(
            sender,
            "Namaste! Welcome to Ketan General Stores (Dombivli).\n"
            "- Paste your grocery list (e.g. '2kg atta, 1L oil') for instant prices\n"
            "- Send ORDER to track your latest order\n"
            f"- Shop online: {site_url}\n"
            "- Reply STOP to unsubscribe from offers",
            "help_reply",
        )
        return

    # 5. Deterministic multilingual grocery list -> priced summary (zero LLM cost!)
    if len(text) >= 4:
        products = [p for p in get_all_products() if p.get("is_visible", True)]
        res = match_grocery_list(text[:1500], products)
        matched = [m for m in res if isinstance(m, dict) and m.get("status") == "matched"]
        unmatched = [m for m in res if isinstance(m, dict) and m.get("status") != "matched"]
        if matched:
            lines = ["Ketan Stores — Estimated List Total:"]
            est_total = 0.0
            for m in matched[:12]:
                cand = m.get("best_match") or (m.get("candidates") or [{}])[0]
                qty = max(1, int(m.get("quantity") or 1))
                price = float(cand.get("price") or 0)
                est_total += price * qty
                lines.append(f"- {qty}x {cand.get('name', m.get('raw_line', 'Item'))} = Rs.{price * qty:.0f}")
            if len(matched) > 12:
                lines.append(f"...+{len(matched) - 12} more items")
            lines.append(f"Est. Total: Rs.{est_total:.0f}")
            if unmatched:
                lines.append(f"Need help finding: {', '.join(str(u.get('raw_line', u))[:24] for u in unmatched[:4])}")
            lines.append(f"Order fast: {site_url}/lists")
            send_text(sender, "\n".join(lines), "list_match_reply")
            return

    send_text(
        sender,
        f"Thank you for messaging Ketan General Stores! Our team will reply shortly, or order directly at {site_url}",
        "fallback_reply",
    )


def build_whatsapp_router(get_current_admin) -> APIRouter:
    r = APIRouter(tags=["whatsapp"])

    @r.get("/api/webhooks/whatsapp")
    def verify_whatsapp_webhook(
        hub_mode: Optional[str] = Query(None, alias="hub.mode"),
        hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
        hub_challenge: Optional[str] = Query(None, alias="hub.challenge"),
    ):
        cfg = get_whatsapp_config()
        if hub_mode == "subscribe" and cfg["verify_token"] and hub_verify_token and hmac.compare_digest(hub_verify_token, cfg["verify_token"]):
            return PlainTextResponse(content=str(hub_challenge or ""), status_code=200)
        raise HTTPException(status_code=403, detail="Webhook verification failed")

    @r.post("/api/webhooks/whatsapp")
    async def receive_whatsapp_webhook(request: Request):
        raw_body = await request.body()
        sig = request.headers.get("x-hub-signature-256")
        if not verify_webhook_signature(raw_body, sig):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")
        try:
            payload = await request.json()
        except Exception:
            return {"status": "ignored"}

        incoming = parse_incoming_webhook(payload)
        processed = 0
        for msg in incoming:
            msg_id = msg.get("message_id", "")
            if msg_id:
                claimed = await asyncio.to_thread(claim_webhook_message_id, msg_id)
                if not claimed:
                    continue
            dispatch_whatsapp_bg(_handle_incoming_message, msg["from"], msg["text"])
            processed += 1
        # Acknowledge immediately (<5s) so Meta/BSP never retries unnecessarily
        return {"status": "ok", "queued": processed}

    @r.get("/api/admin/whatsapp/status")
    def admin_whatsapp_status(admin: dict = Depends(get_current_admin)):
        cfg = get_whatsapp_config()
        stats = get_whatsapp_stats()
        return {
            "provider": cfg["provider"],
            "enabled": cfg["enabled"],
            "admin_phone_configured": bool(cfg["admin_phone"]),
            "business_phone": cfg["business_phone"],
            "webhook_secret_configured": bool(cfg["app_secret"]),
            "verify_token_configured": bool(cfg["verify_token"]),
            "templates_configured": {
                "admin_new_order": bool(cfg["tpl_admin_new_order"]),
                "order_placed": bool(cfg["tpl_order_placed"]),
                "order_ready": bool(cfg["tpl_order_ready"]),
                "order_delivered": bool(cfg["tpl_order_delivered"]),
                "order_cancelled": bool(cfg["tpl_order_cancelled"]),
                "payment_rejected": bool(cfg["tpl_payment_rejected"]),
                "otp": bool(cfg["tpl_otp"]),
            },
            "stats": stats,
        }

    @r.get("/api/admin/whatsapp/templates")
    async def admin_whatsapp_templates(admin: dict = Depends(get_current_admin)):
        """List approved Meta templates directly from ChatHub/MBG Card."""
        return await asyncio.to_thread(list_provider_templates)

    @r.post("/api/admin/whatsapp/test")
    async def admin_whatsapp_test(admin: dict = Depends(get_current_admin)):
        cfg = get_whatsapp_config()
        if not cfg["enabled"] or not cfg["admin_phone"]:
            raise HTTPException(status_code=503, detail="Set WHATSAPP_API_URL, WHATSAPP_API_KEY, and ADMIN_WHATSAPP_PHONE first.")
        res = await asyncio.to_thread(
            notify_admin_new_order,
            "TEST-1",
            "Test Order",
            cfg["admin_phone"],
            [{"quantity": 1, "name": "KGS Connectivity Test"}],
            100.0,
            "cod",
            "pickup",
            None,
            True,
        )
        return res

    @r.post("/api/admin/whatsapp/send-reorder-nudges")
    async def admin_send_reorder_nudges(limit: int = 20, admin: dict = Depends(get_current_admin)):
        """Send opt-in reorder reminders to customers with cyclical items due (capped at 50/call)."""
        cfg = get_whatsapp_config()
        if not cfg["enabled"]:
            raise HTTPException(status_code=503, detail="WhatsApp API is not configured yet.")
        from database import get_all_customers
        cap = max(1, min(int(limit or 20), 50))
        customers = await asyncio.to_thread(get_all_customers)
        queued = 0
        for c in customers:
            if queued >= cap:
                break
            phone = str(c.get("phone") or "")
            if phone.startswith("email_") or not c.get("whatsapp_opt_in", True):
                continue
            reminders = await asyncio.to_thread(get_smart_reorder_reminders, phone, 3)
            if not reminders:
                continue
            names = ", ".join(p.get("name", "")[:24] for p in reminders[:3] if p.get("name"))
            if names:
                dispatch_whatsapp_bg(
                    send_text,
                    phone,
                    f"Namaste! Time to restock {names}? Reorder in 1 tap: https://ketanstores.in/lists (Reply STOP to opt out)",
                    "reorder_nudge",
                )
                queued += 1
        return {"queued": queued}

    return r
