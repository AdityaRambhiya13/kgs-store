"""Optional transactional Email OTP sender (Brevo 300/day free or Resend 100/day free)."""
import os
import requests


def get_email_otp_config() -> dict:
    provider = os.getenv("EMAIL_OTP_PROVIDER", "").strip().lower()
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    email_from = os.getenv("EMAIL_FROM", "").strip()

    if not provider:
        if brevo_key:
            provider = "brevo"
        elif resend_key:
            provider = "resend"

    api_key = brevo_key if provider == "brevo" else resend_key if provider == "resend" else ""
    enabled = bool(provider in ("brevo", "resend") and api_key and email_from)
    return {
        "provider": provider,
        "api_key": api_key,
        "email_from": email_from,
        "email_from_name": os.getenv("EMAIL_FROM_NAME", "Ketan General Stores").strip(),
        "enabled": enabled,
    }


def is_email_otp_enabled() -> bool:
    return bool(get_email_otp_config()["enabled"])


def send_email_otp(to_email: str, code: str) -> dict:
    """Send a 6-digit login/signup OTP via Brevo or Resend REST API."""
    cfg = get_email_otp_config()
    if not cfg["enabled"]:
        return {"ok": False, "skipped": True, "reason": "email_otp_not_configured"}

    subject = f"{code} is your Ketan General Stores verification code"
    html_body = (
        f"<div style='font-family:Arial,sans-serif;max-width:420px;margin:auto;padding:20px;border:1px solid #e2e8f0;border-radius:12px'>"
        f"<h2 style='color:#2563eb;margin:0 0 8px'>Ketan General Stores</h2>"
        f"<p style='color:#334155;font-size:14px'>Your one-time verification code is:</p>"
        f"<div style='font-size:32px;font-weight:800;letter-spacing:8px;color:#0f172a;margin:16px 0'>{code}</div>"
        f"<p style='color:#64748b;font-size:12px'>Valid for 5 minutes. If you didn't request this, you can safely ignore this email.</p>"
        f"</div>"
    )
    text_body = f"Your Ketan General Stores verification code is {code}. Valid for 5 minutes."

    try:
        if cfg["provider"] == "brevo":
            resp = requests.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": cfg["api_key"], "Content-Type": "application/json"},
                json={
                    "sender": {"name": cfg["email_from_name"], "email": cfg["email_from"]},
                    "to": [{"email": to_email}],
                    "subject": subject,
                    "htmlContent": html_body,
                    "textContent": text_body,
                },
                timeout=8,
            )
        else:
            resp = requests.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
                json={
                    "from": f"{cfg['email_from_name']} <{cfg['email_from']}>",
                    "to": [to_email],
                    "subject": subject,
                    "html": html_body,
                    "text": text_body,
                },
                timeout=8,
            )
        ok = 200 <= resp.status_code < 300
        return {"ok": ok, "status_code": resp.status_code, "error": "" if ok else resp.text[:200]}
    except Exception as exc:
        return {"ok": False, "status_code": 0, "error": str(exc)}
