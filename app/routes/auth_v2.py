"""Auth v2 router: Google Sign-In, Email OTP (Brevo/Resend), and verified-phone binding."""
import asyncio
import json
import os
import re
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from db_auth_whatsapp import (
    bind_verified_phone,
    consume_verification_code,
    create_verification_code,
    get_active_verification_code,
    get_customer_by_email_ci,
    increment_verification_attempts,
    upsert_email_customer,
)
from services.email_otp import is_email_otp_enabled, send_email_otp
from services.google_auth import is_google_auth_enabled, verify_google_id_token
from services.phone_validation import (
    generate_otp_code,
    generate_verify_link_code,
    hash_otp,
    validate_real_indian_phone,
    verify_otp_hash,
)
from services.whatsapp import get_whatsapp_config, send_whatsapp_otp

_bearer = HTTPBearer()


class GoogleLoginBody(BaseModel):
    credential: str = Field(..., min_length=20, max_length=4096)


class EmailOtpSendBody(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)


class EmailOtpVerifyBody(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    name: str = Field("", max_length=60)


class PhoneVerifyStartBody(BaseModel):
    phone: str = Field(..., min_length=10, max_length=16)
    mode: Literal["whatsapp_link", "whatsapp_otp"] = "whatsapp_link"


class PhoneVerifyConfirmBody(BaseModel):
    phone: str = Field(..., min_length=10, max_length=16)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


def _clean_email(raw: str) -> str:
    email = raw.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    return email


def _require_verified_phone_flag() -> bool:
    return os.getenv("REQUIRE_VERIFIED_PHONE", "false").lower() == "true"


def _build_customer_auth_response(cust: dict, create_token_fn) -> dict:
    phone = cust["phone"]
    tv = int(cust.get("token_version") or 0)
    is_temp = str(phone).startswith("email_")
    phone_verified = bool(cust.get("phone_verified")) and not is_temp
    jwt_payload = {"role": "customer", "phone": phone, "tv": tv}
    if is_temp and cust.get("email"):
        jwt_payload["email"] = cust["email"]
    token = create_token_fn(jwt_payload, timedelta(days=7))
    parsed_addr = None
    if cust.get("address"):
        try:
            parsed_addr = json.loads(cust["address"])
        except Exception:
            parsed_addr = cust["address"]
    return {
        "verified": True,
        "phone": "" if is_temp else phone,
        "name": cust.get("name"),
        "email": cust.get("email"),
        "email_verified": bool(cust.get("email_verified")),
        "phone_verified": phone_verified,
        "whatsapp_opt_in": bool(cust.get("whatsapp_opt_in", True)),
        "needs_phone_verification": not phone_verified,
        "address": parsed_addr,
        "access_token": token,
    }


def build_auth_v2_router(
    check_rate_limit,
    create_access_token,
    get_current_customer,
    decode_customer_jwt=None,
) -> APIRouter:
    """Attach routes with main app's rate limiter, JWT issuer, and auth dependency."""
    r = APIRouter(prefix="/api/auth", tags=["auth-v2"])

    @r.get("/providers")
    def get_auth_providers():
        wa = get_whatsapp_config()
        return {
            "google_enabled": is_google_auth_enabled(),
            "email_otp_enabled": is_email_otp_enabled(),
            "whatsapp_otp_enabled": wa["enabled"],
            "whatsapp_link_enabled": bool(wa["business_phone"]),
            "whatsapp_business_phone": wa["business_phone"],
            "require_verified_phone": _require_verified_phone_flag(),
        }

    @r.post("/google")
    async def google_login(body: GoogleLoginBody, request: Request):
        check_rate_limit(request, limit=15, window=60, scope="auth-google")
        try:
            claims = await asyncio.to_thread(verify_google_id_token, body.credential)
        except ValueError as err:
            raise HTTPException(status_code=401, detail=str(err))
        except Exception:
            raise HTTPException(status_code=401, detail="Google token verification failed.")

        cust = await asyncio.to_thread(
            upsert_email_customer,
            claims["email"],
            claims["name"],
            "google",
            claims["sub"],
        )
        return _build_customer_auth_response(cust, create_access_token)

    @r.post("/email-otp/send")
    async def email_otp_send(body: EmailOtpSendBody, request: Request):
        check_rate_limit(request, limit=5, window=300, scope="auth-email-otp-send")
        if not is_email_otp_enabled():
            raise HTTPException(status_code=503, detail="Email OTP is not configured yet. Please use Google or Phone PIN.")
        email = _clean_email(body.email)
        code = generate_otp_code(6)
        await asyncio.to_thread(
            create_verification_code,
            "email_otp",
            email,
            hash_otp(code),
            None,
            None,
            5,
        )
        res = await asyncio.to_thread(send_email_otp, email, code)
        if not res.get("ok"):
            raise HTTPException(status_code=502, detail="Could not send verification email right now. Please retry.")
        return {"sent": True, "message": "6-digit code sent to your email (valid 5 minutes)."}

    @r.post("/email-otp/verify")
    async def email_otp_verify(body: EmailOtpVerifyBody, request: Request):
        check_rate_limit(request, limit=10, window=60, scope="auth-email-otp-verify")
        email = _clean_email(body.email)
        rec = await asyncio.to_thread(get_active_verification_code, "email_otp", email)
        if not rec:
            raise HTTPException(status_code=400, detail="Verification code expired or not found. Request a new code.")
        if int(rec.get("attempts") or 0) >= 5:
            raise HTTPException(status_code=423, detail="Too many wrong attempts. Request a new code.")
        if not verify_otp_hash(body.otp, rec["code_hash"]):
            attempts = await asyncio.to_thread(increment_verification_attempts, rec["id"])
            left = max(0, 5 - attempts)
            raise HTTPException(status_code=401, detail=f"Invalid code ({left} attempts left).")
        await asyncio.to_thread(consume_verification_code, rec["id"])
        display_name = body.name.strip() or email.split("@")[0]
        cust = await asyncio.to_thread(upsert_email_customer, email, display_name, "email_otp", None)
        return _build_customer_auth_response(cust, create_access_token)

    @r.post("/phone/start-verification")
    async def phone_start_verification(
        body: PhoneVerifyStartBody,
        request: Request,
        customer: dict = Depends(get_current_customer),
    ):
        check_rate_limit(request, limit=5, window=300, scope="phone-verify-start")
        try:
            real_phone = validate_real_indian_phone(body.phone)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))

        account_key = customer.get("phone")
        wa = get_whatsapp_config()

        if body.mode == "whatsapp_otp":
            if not wa["enabled"]:
                raise HTTPException(
                    status_code=503,
                    detail="Outbound WhatsApp OTP is not configured yet. Use free Tap-to-Verify on WhatsApp instead.",
                )
            code = generate_otp_code(6)
            await asyncio.to_thread(
                create_verification_code,
                "phone_otp",
                real_phone,
                hash_otp(code),
                account_key,
                None,
                5,
            )
            res = await asyncio.to_thread(send_whatsapp_otp, real_phone, code)
            if not res.get("ok"):
                raise HTTPException(status_code=502, detail="Could not send WhatsApp OTP. Try Tap-to-Verify instead.")
            return {"mode": "whatsapp_otp", "sent": True, "phone": real_phone, "message": "6-digit OTP sent to your WhatsApp."}

        # Zero-cost incoming WhatsApp verification: user sends VERIFY-XXXXXX from their real number
        if not wa["business_phone"]:
            raise HTTPException(
                status_code=503,
                detail="WhatsApp business number is not configured yet. Please contact the store.",
            )
        link_token = generate_verify_link_code()
        await asyncio.to_thread(
            create_verification_code,
            "phone_link",
            real_phone,
            hash_otp(link_token),
            account_key,
            link_token,
            10,
        )
        biz = f"91{wa['business_phone']}" if len(wa["business_phone"]) == 10 else wa["business_phone"]
        from urllib.parse import quote
        wa_url = f"https://wa.me/{biz}?text={quote(link_token)}"
        return {
            "mode": "whatsapp_link",
            "phone": real_phone,
            "verify_code": link_token,
            "wa_url": wa_url,
            "message": "Tap the button to send the pre-filled code from your WhatsApp number (free verification).",
        }

    @r.post("/phone/confirm-otp")
    async def phone_confirm_otp(
        body: PhoneVerifyConfirmBody,
        request: Request,
        customer: dict = Depends(get_current_customer),
    ):
        check_rate_limit(request, limit=10, window=60, scope="phone-verify-confirm")
        try:
            real_phone = validate_real_indian_phone(body.phone)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))

        rec = await asyncio.to_thread(get_active_verification_code, "phone_otp", real_phone)
        if not rec or rec.get("account_key") != customer.get("phone"):
            raise HTTPException(status_code=400, detail="OTP expired or not found. Request a new code.")
        if int(rec.get("attempts") or 0) >= 5:
            raise HTTPException(status_code=423, detail="Too many wrong attempts. Request a new OTP.")
        if not verify_otp_hash(body.otp, rec["code_hash"]):
            attempts = await asyncio.to_thread(increment_verification_attempts, rec["id"])
            left = max(0, 5 - attempts)
            raise HTTPException(status_code=401, detail=f"Invalid OTP ({left} attempts left).")

        await asyncio.to_thread(consume_verification_code, rec["id"])
        try:
            updated = await asyncio.to_thread(bind_verified_phone, customer.get("phone"), real_phone)
        except ValueError as err:
            raise HTTPException(status_code=409, detail=str(err))
        if not updated:
            raise HTTPException(status_code=404, detail="Account not found.")
        return _build_customer_auth_response(updated, create_access_token)

    @r.get("/phone/verification-status")
    async def phone_verification_status(credentials: HTTPAuthorizationCredentials = Depends(_bearer)):
        """Check whether the customer's phone is verified (safely handles email_* -> real_phone promotion)."""
        from database import get_customer

        if decode_customer_jwt is None:
            raise HTTPException(status_code=500, detail="Verification decoder not configured.")
        payload = decode_customer_jwt(credentials.credentials)
        acct_key = str(payload.get("phone") or "")
        token_tv = int(payload.get("tv", -1))

        cust = await asyncio.to_thread(get_customer, acct_key) if acct_key else None
        if cust:
            if int(cust.get("token_version") or 0) != token_tv:
                raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
        elif acct_key.startswith("email_") and payload.get("email"):
            # Temporary email_* account may have just been promoted to real_phone by the WhatsApp webhook.
            promoted = await asyncio.to_thread(get_customer_by_email_ci, str(payload["email"]))
            if (
                promoted
                and not str(promoted["phone"]).startswith("email_")
                and bool(promoted.get("phone_verified"))
                and bool(promoted.get("email_verified"))
                and int(promoted.get("token_version") or 0) == token_tv
            ):
                return {"phone_verified": True, **_build_customer_auth_response(promoted, create_access_token)}
            raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
        else:
            raise HTTPException(status_code=401, detail="Session expired. Please log in again.")

        is_temp = str(cust["phone"]).startswith("email_")
        verified = bool(cust.get("phone_verified")) and not is_temp
        if verified and acct_key != cust["phone"]:
            return {"phone_verified": True, **_build_customer_auth_response(cust, create_access_token)}
        return {"phone_verified": verified, "phone": "" if is_temp else cust["phone"]}

    return r
