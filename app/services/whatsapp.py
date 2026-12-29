"""Provider-agnostic WhatsApp Business API adapter (MBG Card BSP or direct Meta Cloud API).

All network calls are safe no-ops when credentials are not configured, and execute in
background threads so order placement never stalls on third-party latency.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

import requests

from services.phone_validation import normalize_indian_phone, to_whatsapp_e164

logger = logging.getLogger("kgs.whatsapp")


MBG_DEFAULT_BASE_URL = "https://consolewebwhatsapp.digitalmbg.com/api"


def get_whatsapp_config() -> dict:
    """Read current WhatsApp integration settings from environment."""
    provider = os.getenv("WHATSAPP_PROVIDER", "mbg").strip().lower()
    api_url = os.getenv("WHATSAPP_API_URL", "").strip().rstrip("/")
    api_key = os.getenv("WHATSAPP_API_KEY", "").strip()
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    business_phone = normalize_indian_phone(os.getenv("WHATSAPP_BUSINESS_PHONE", "919987502271"))
    admin_phone = normalize_indian_phone(os.getenv("ADMIN_WHATSAPP_PHONE", ""))

    # Provider-specific default base URLs and auth headers
    if provider == "mbg":
        if not api_url:
            api_url = MBG_DEFAULT_BASE_URL
        default_header, default_scheme = "x-api-key", ""
    else:
        if provider == "meta" and not api_url and phone_number_id:
            api_url = f"https://graph.facebook.com/v21.0/{phone_number_id}/messages"
        default_header, default_scheme = "Authorization", "Bearer"

    auth_header = os.getenv("WHATSAPP_AUTH_HEADER", "").strip() or default_header
    auth_scheme_raw = os.getenv("WHATSAPP_AUTH_SCHEME")
    auth_scheme = auth_scheme_raw.strip() if auth_scheme_raw is not None else default_scheme

    enabled = bool(api_url and api_key)
    return {
        "provider": provider,
        "enabled": enabled,
        "api_url": api_url,
        "api_key": api_key,
        "auth_header": auth_header,
        "auth_scheme": auth_scheme,
        "phone_number_id": phone_number_id,
        "business_phone": business_phone,
        "admin_phone": admin_phone,
        "verify_token": os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "").strip(),
        "app_secret": os.getenv("WHATSAPP_APP_SECRET", "").strip(),
        "template_lang": os.getenv("WHATSAPP_TEMPLATE_LANG", "en").strip(),
        "tpl_admin_new_order": os.getenv("WHATSAPP_TPL_ADMIN_NEW_ORDER", "").strip(),
        "tpl_order_placed": os.getenv("WHATSAPP_TPL_ORDER_PLACED", "").strip(),
        "tpl_order_ready": os.getenv("WHATSAPP_TPL_ORDER_READY", "").strip(),
        "tpl_order_delivered": os.getenv("WHATSAPP_TPL_ORDER_DELIVERED", "").strip(),
        "tpl_order_cancelled": os.getenv("WHATSAPP_TPL_ORDER_CANCELLED", "").strip(),
        "tpl_payment_rejected": os.getenv("WHATSAPP_TPL_PAYMENT_REJECTED", "").strip(),
        "tpl_otp": os.getenv("WHATSAPP_TPL_OTP", "").strip(),
        "customer_alerts_enabled": os.getenv("WHATSAPP_CUSTOMER_ALERTS", "false").strip().lower() == "true",
    }


def _resolve_endpoint(cfg: dict, kind: str) -> str:
    """Resolve exact endpoint URL for send_text, send_template, or list_templates."""
    base = cfg["api_url"].rstrip("/")
    if cfg["provider"] == "mbg":
        # Allow user to pass either base URL (/api) or full endpoint path
        if base.endswith("/whatsapp/send_text") or base.endswith("/whatsapp/send_meta_templet"):
            base = base.rsplit("/whatsapp/", 1)[0]
        if kind == "text":
            return f"{base}/whatsapp/send_text"
        if kind == "template":
            return f"{base}/whatsapp/send_meta_templet"
        if kind == "templates":
            return f"{base}/whatsapp/get_my_meta_templets"
    return base


def _build_headers(cfg: dict) -> dict:
    header_name = cfg["auth_header"] or "Authorization"
    scheme = cfg["auth_scheme"]
    auth_value = f"{scheme} {cfg['api_key']}" if scheme else cfg["api_key"]
    return {
        "Content-Type": "application/json",
        header_name: auth_value,
    }


def build_template_payload(
    to_phone: str,
    template_name: str,
    params: List[str],
    cfg: Optional[dict] = None,
    sender_name: Optional[str] = None,
) -> dict:
    """Build exact template JSON for ChatHub/MBG Card or Meta Cloud API."""
    c = cfg or get_whatsapp_config()
    dest = to_whatsapp_e164(to_phone)
    str_params = [str(p)[:1024] for p in params]
    if c["provider"] == "mbg":
        payload: dict = {
            "templateName": template_name,
            "to": dest,
            "variables": {"body": str_params},
        }
        if sender_name:
            payload["senderName"] = str(sender_name)[:80]
        return payload
    if c["provider"] == "mbg_simple":
        return {
            "to": dest,
            "template_name": template_name,
            "language": c["template_lang"],
            "variables": str_params,
        }
    components = []
    if str_params:
        components.append({
            "type": "body",
            "parameters": [{"type": "text", "text": val} for val in str_params],
        })
    return {
        "messaging_product": "whatsapp",
        "to": dest,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": c["template_lang"]},
            "components": components,
        },
    }


def build_text_payload(to_phone: str, body: str, cfg: Optional[dict] = None) -> dict:
    c = cfg or get_whatsapp_config()
    dest = to_whatsapp_e164(to_phone)
    text = str(body or "")[:4096]
    if c["provider"] == "mbg":
        return {
            "text": text,
            "senderId": dest,
        }
    if c["provider"] == "mbg_simple":
        return {"to": dest, "type": "text", "message": text}
    return {
        "messaging_product": "whatsapp",
        "to": dest,
        "type": "text",
        "text": {"preview_url": False, "body": text},
    }


def _post_with_retry(url: str, headers: dict, payload: dict, timeout: int = 8) -> dict:
    """Send HTTP POST with 1 retry on transient network/5xx errors."""
    last_err = None
    for attempt in range(2):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if 200 <= resp.status_code < 300:
                return {"ok": True, "status_code": resp.status_code, "body": resp.text[:300]}
            if resp.status_code < 500 and resp.status_code != 429:
                return {"ok": False, "status_code": resp.status_code, "error": resp.text[:300]}
            last_err = f"HTTP {resp.status_code}"
        except Exception as exc:
            last_err = str(exc)
    return {"ok": False, "status_code": 0, "error": last_err or "request_failed"}


def _log_safe(direction: str, phone: str, event_type: str, ok: bool, detail: str = "") -> None:
    try:
        from db_auth_whatsapp import log_whatsapp_message
        log_whatsapp_message(direction, phone, event_type, "sent" if ok else "failed", detail[:300])
    except Exception:
        pass


def send_template(to_phone: str, template_name: str, params: List[str], event_type: str = "template", sender_name: Optional[str] = None) -> dict:
    cfg = get_whatsapp_config()
    if not cfg["enabled"] or not to_phone or not template_name:
        return {"ok": False, "skipped": True, "reason": "not_configured"}
    payload = build_template_payload(to_phone, template_name, params, cfg, sender_name=sender_name)
    url = _resolve_endpoint(cfg, "template")
    res = _post_with_retry(url, _build_headers(cfg), payload)
    _log_safe("outbound", to_phone, event_type, bool(res.get("ok")), res.get("error", ""))
    return res


def send_text(to_phone: str, message: str, event_type: str = "text") -> dict:
    cfg = get_whatsapp_config()
    if not cfg["enabled"] or not to_phone or not message:
        return {"ok": False, "skipped": True, "reason": "not_configured"}
    payload = build_text_payload(to_phone, message, cfg)
    url = _resolve_endpoint(cfg, "text")
    res = _post_with_retry(url, _build_headers(cfg), payload)
    _log_safe("outbound", to_phone, event_type, bool(res.get("ok")), res.get("error", ""))
    return res


def list_provider_templates() -> dict:
    """Fetch approved WhatsApp templates from MBG Card (/whatsapp/get_my_meta_templets)."""
    cfg = get_whatsapp_config()
    if not cfg["enabled"] or cfg["provider"] != "mbg":
        return {"ok": False, "skipped": True, "templates": []}
    try:
        url = _resolve_endpoint(cfg, "templates")
        resp = requests.get(url, headers=_build_headers(cfg), timeout=8)
        if 200 <= resp.status_code < 300:
            return {"ok": True, "data": resp.json()}
        return {"ok": False, "status_code": resp.status_code, "error": resp.text[:300]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def dispatch_whatsapp_bg(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
    """Fire-and-forget WhatsApp call in a worker thread without blocking FastAPI."""
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(asyncio.to_thread(_safe_run, fn, *args, **kwargs))
    except RuntimeError:
        _safe_run(fn, *args, **kwargs)


def _safe_run(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        logger.warning(f"Background WhatsApp dispatch failed: {exc}")


# ── Domain Notification Helpers ───────────────────────────────────────────────

def _format_items_summary(items: list, max_items: int = 8) -> str:
    if not items:
        return "No items"
    lines = [f"{it.get('quantity', 1)}x {it.get('name', 'Item')}" for it in items[:max_items]]
    if len(items) > max_items:
        lines.append(f"+{len(items) - max_items} more")
    return ", ".join(lines)


def send_whatsapp_otp(phone: str, code: str) -> dict:
    cfg = get_whatsapp_config()
    if cfg["tpl_otp"]:
        return send_template(phone, cfg["tpl_otp"], [code], event_type="auth_otp")
    return send_text(
        phone,
        f"Your Ketan General Stores verification code is *{code}*. Valid for 5 minutes. Do not share it.",
        event_type="auth_otp",
    )


def notify_admin_new_order(
    token: str,
    customer_name: str,
    phone: str,
    items: list,
    total: float,
    payment_method: str,
    delivery_type: str,
    delivery_slot: Optional[str] = None,
    phone_verified: bool = False,
) -> dict:
    cfg = get_whatsapp_config()
    admin_phone = cfg["admin_phone"]
    if not admin_phone or not cfg["enabled"]:
        return {"ok": False, "skipped": True, "reason": "admin_phone_or_api_unset"}
    summary = _format_items_summary(items)
    verified_tag = "Verified" if phone_verified else "Unverified"
    if cfg["tpl_admin_new_order"]:
        return send_template(
            admin_phone,
            cfg["tpl_admin_new_order"],
            [str(token), customer_name or "Customer", f"{phone} - {verified_tag}", f"Rs.{total:.0f}", payment_method.upper(), summary],
            event_type="admin_new_order",
        )
    text = (
        f"New KGS Order #{token}\n"
        f"Customer: {customer_name or 'Customer'} ({phone} - {verified_tag})\n"
        f"Total: Rs.{total:.0f} ({payment_method.upper()} | {delivery_type}{' ' + delivery_slot if delivery_slot else ''})\n"
        f"Items: {summary}"
    )
    return send_text(admin_phone, text, event_type="admin_new_order")


def notify_admin_payment_ref(token: str, payment_ref: str, customer_phone: str) -> dict:
    cfg = get_whatsapp_config()
    if not cfg["admin_phone"] or not cfg["enabled"]:
        return {"ok": False, "skipped": True}
    text = f"UPI UTR submitted for Order #{token}\nCustomer: {customer_phone}\nUTR: {payment_ref}"
    return send_text(cfg["admin_phone"], text, event_type="admin_payment_ref")


def notify_customer_order_event(
    phone: str,
    token: str,
    event: str,
    total: float = 0.0,
    delivery_type: str = "pickup",
    otp: Optional[str] = None,
) -> dict:
    """Send customer lifecycle notification using approved template or text fallback."""
    cfg = get_whatsapp_config()
    if not cfg["customer_alerts_enabled"]:
        return {"ok": False, "skipped": True, "reason": "customer_alerts_disabled"}
    if not cfg["enabled"] or not phone:
        return {"ok": False, "skipped": True}
    site_url = os.getenv("PUBLIC_SITE_URL", "https://ketanstores.in").rstrip("/")
    track_url = f"{site_url}/status/{quote(str(token))}"

    if event == "placed":
        if cfg["tpl_order_placed"]:
            return send_template(phone, cfg["tpl_order_placed"], [str(token), f"Rs.{total:.0f}", track_url], "order_placed")
        return send_text(phone, f"Order #{token} placed at Ketan General Stores! Total: Rs.{total:.0f}. Track: {track_url}", "order_placed")
    if event == "ready":
        if cfg["tpl_order_ready"]:
            return send_template(phone, cfg["tpl_order_ready"], [str(token), str(otp or "Pickup"), track_url], "order_ready")
        otp_line = f" Share Delivery OTP: *{otp}*." if (delivery_type == "delivery" and otp) else " Ready for store pickup."
        return send_text(phone, f"Order #{token} is ready!{otp_line} Track: {track_url}", "order_ready")
    if event == "payment_rejected":
        if cfg["tpl_payment_rejected"]:
            return send_template(phone, cfg["tpl_payment_rejected"], [str(token), track_url], "payment_rejected")
        return send_text(phone, f"UPI payment for Order #{token} could not be verified. Check status or retry: {track_url}", "payment_rejected")
    if event == "delivered":
        if cfg["tpl_order_delivered"]:
            return send_template(phone, cfg["tpl_order_delivered"], [str(token), track_url], "order_delivered")
        return send_text(phone, f"Order #{token} delivered! Thank you for shopping at Ketan General Stores. Bill: {site_url}/orders/{quote(str(token))}/bill", "order_delivered")
    if event == "cancelled":
        if cfg["tpl_order_cancelled"]:
            return send_template(phone, cfg["tpl_order_cancelled"], [str(token)], "order_cancelled")
        return send_text(phone, f"Order #{token} has been cancelled. Any reserved stock has been released.", "order_cancelled")
    return {"ok": False, "skipped": True, "reason": f"unknown_event:{event}"}


# ── Incoming Webhook Signature & Payload Parsing ──────────────────────────────

def verify_webhook_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC header when WHATSAPP_APP_SECRET is configured."""
    secret = get_whatsapp_config()["app_secret"]
    if not secret:
        # Allowed only when secret is not configured; strongly recommended in production.
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided = signature_header[7:].strip()
    return hmac.compare_digest(expected, provided)


def parse_incoming_webhook(payload: Any) -> List[Dict[str, str]]:
    """Extract normalized incoming messages from Meta Cloud API OR flat BSP webhook JSON."""
    if not isinstance(payload, dict):
        return []
    messages: List[Dict[str, str]] = []

    # 1. Official Meta WhatsApp Cloud API webhook structure
    if payload.get("object") == "whatsapp_business_account" or "entry" in payload:
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for msg in value.get("messages") or []:
                    msg_id = str(msg.get("id") or "")
                    sender = normalize_indian_phone(msg.get("from"))
                    text = ""
                    mtype = msg.get("type")
                    if mtype == "text":
                        text = str((msg.get("text") or {}).get("body") or "").strip()
                    elif mtype == "button":
                        text = str((msg.get("button") or {}).get("text") or "").strip()
                    elif mtype == "interactive":
                        inter = msg.get("interactive") or {}
                        text = str(
                            (inter.get("button_reply") or {}).get("title")
                            or (inter.get("list_reply") or {}).get("title")
                            or ""
                        ).strip()
                    if sender and text:
                        messages.append({"message_id": msg_id, "from": sender, "text": text})
        return messages

    # 2. Generic flat BSP webhook structure (e.g., MBG Card / Zapier-style webhook)
    sender = normalize_indian_phone(payload.get("from") or payload.get("phone") or payload.get("sender"))
    text = payload.get("text") or payload.get("message") or payload.get("body") or ""
    if isinstance(text, dict):
        text = text.get("body") or ""
    text = str(text).strip()
    msg_id = str(payload.get("message_id") or payload.get("id") or payload.get("wamid") or "")
    if sender and text:
        messages.append({"message_id": msg_id, "from": sender, "text": text})
    return messages


def is_opt_in_enabled_for_customer(phone: str) -> bool:
    try:
        from database import get_customer
        cust = get_customer(phone)
        if not cust:
            return True
        return bool(cust.get("whatsapp_opt_in", True))
    except Exception:
        return True
