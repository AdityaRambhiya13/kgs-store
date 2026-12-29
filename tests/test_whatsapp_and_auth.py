"""Zero-DB unit tests for phone validation, OTP hashing, Google auth, Email OTP, and WhatsApp integration."""
import hashlib
import hmac
import os
import sys
import pytest

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from services.phone_validation import (
    generate_otp_code,
    generate_verify_link_code,
    hash_otp,
    is_junk_phone,
    normalize_indian_phone,
    to_whatsapp_e164,
    validate_real_indian_phone,
    verify_otp_hash,
)
from services.whatsapp import (
    build_template_payload,
    build_text_payload,
    parse_incoming_webhook,
    verify_webhook_signature,
)
from services.google_auth import verify_google_id_token
from models import SignupRequest


def test_junk_phone_blocker_rejects_fakes_and_accepts_real():
    assert normalize_indian_phone("+91 98204-71935") == "9820471935"
    assert to_whatsapp_e164("9820471935") == "919820471935"

    fakes = [
        "9999999999",
        "8888888888",
        "7777777777",
        "1234567890",
        "9876543210",
        "9898989898",
        "9123456789",
        "5820123456",
        "9999999998",
        "9000090000",
    ]
    for f in fakes:
        assert is_junk_phone(f) is True, f"Expected fake phone rejected: {f}"
        with pytest.raises(ValueError):
            validate_real_indian_phone(f)
        with pytest.raises(Exception):
            SignupRequest(
                name="Test",
                phone=f,
                pin="1234",
                security_question="Pet?",
                security_answer="Rex",
            )

    reals = ["9820471935", "9967451283", "8108234590", "7045891236"]
    for r in reals:
        assert is_junk_phone(r) is False, f"Expected valid phone accepted: {r}"
        assert validate_real_indian_phone(r) == r


def test_otp_generation_and_salted_constant_time_verify():
    otp = generate_otp_code(6)
    assert len(otp) == 6 and otp.isdigit()
    hashed = hash_otp(otp)
    assert verify_otp_hash(otp, hashed) is True
    assert verify_otp_hash("000000" if otp != "000000" else "111111", hashed) is False
    assert verify_otp_hash(otp, "badhash") is False

    link_code = generate_verify_link_code()
    assert link_code.startswith("VERIFY-") and len(link_code) == 13
    lh = hash_otp(link_code)
    assert verify_otp_hash(link_code.lower(), lh) is True


def test_whatsapp_payload_builders_meta_and_mbg_simple():
    from services.whatsapp import _resolve_endpoint

    # Exact ChatHub / MBG Card contract
    mbg_cfg = {"provider": "mbg", "api_url": "https://consolewebwhatsapp.digitalmbg.com/api", "template_lang": "en"}
    assert _resolve_endpoint(mbg_cfg, "text") == "https://consolewebwhatsapp.digitalmbg.com/api/whatsapp/send_text"
    assert _resolve_endpoint(mbg_cfg, "template") == "https://consolewebwhatsapp.digitalmbg.com/api/whatsapp/send_meta_templet"
    assert _resolve_endpoint(mbg_cfg, "templates") == "https://consolewebwhatsapp.digitalmbg.com/api/whatsapp/get_my_meta_templets"
    mbg_tpl = build_template_payload("9820471935", "login", ["123456"], cfg=mbg_cfg, sender_name="Aditya")
    assert mbg_tpl == {
        "templateName": "login",
        "to": "919820471935",
        "variables": {"body": ["123456"]},
        "senderName": "Aditya",
    }
    mbg_txt = build_text_payload("9820471935", "Hello KGS", cfg=mbg_cfg)
    assert mbg_txt == {"text": "Hello KGS", "senderId": "919820471935"}

    # Direct Meta Cloud API contract
    meta_cfg = {"provider": "meta", "template_lang": "en"}
    p = build_template_payload("9820471935", "order_placed", ["105", "Rs.450"], cfg=meta_cfg)
    assert p["messaging_product"] == "whatsapp"
    assert p["to"] == "919820471935"
    assert p["template"]["name"] == "order_placed"
    assert p["template"]["components"][0]["parameters"][1]["text"] == "Rs.450"

    simple_cfg = {"provider": "mbg_simple", "template_lang": "en"}
    sp = build_template_payload("9820471935", "order_placed", ["105", "Rs.450"], cfg=simple_cfg)
    assert sp["to"] == "919820471935"
    assert sp["variables"] == ["105", "Rs.450"]

    tp = build_text_payload("9820471935", "Hello KGS", cfg=meta_cfg)
    assert tp["text"]["body"] == "Hello KGS"


def test_whatsapp_webhook_signature_and_dual_payload_parser(monkeypatch):
    raw = b'{"test":1}'
    secret = "test_app_secret_123"
    monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)
    good_sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(raw, good_sig) is True
    assert verify_webhook_signature(raw, "sha256=deadbeef") is False
    assert verify_webhook_signature(raw, None) is False

    # Official Meta Cloud API shape
    meta_payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "changes": [{
                "value": {
                    "messages": [{
                        "id": "wamid.123",
                        "from": "919820123456",
                        "type": "text",
                        "text": {"body": "2kg atta, 1L oil"},
                    }]
                }
            }]
        }],
    }
    parsed_meta = parse_incoming_webhook(meta_payload)
    assert parsed_meta == [{"message_id": "wamid.123", "from": "9820123456", "text": "2kg atta, 1L oil"}]

    # Flat MBG/BSP shape
    flat_payload = {"from": "+91 9820123456", "message": "VERIFY-ABC234", "message_id": "mbg-9"}
    parsed_flat = parse_incoming_webhook(flat_payload)
    assert parsed_flat == [{"message_id": "mbg-9", "from": "9820123456", "text": "VERIFY-ABC234"}]


def test_google_auth_fails_cleanly_when_unconfigured(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    with pytest.raises(ValueError):
        verify_google_id_token("fake.token.value.long.enough")


def test_whatsapp_incoming_grocery_list_uses_real_matcher_output(monkeypatch):
    import routes.whatsapp_webhook as wh

    sent_msgs = []
    monkeypatch.setattr(
        wh,
        "get_all_products",
        lambda: [
            {"id": 1, "name": "Aashirvaad Atta 5kg", "base_name": "Aashirvaad Atta", "price": 260, "mrp": 280, "category": "Atta, Rice & Dal", "unit": "5kg", "is_visible": True, "in_stock": True},
        ],
    )
    monkeypatch.setattr(wh, "log_whatsapp_message", lambda *a, **kw: None)
    monkeypatch.setattr(wh, "send_text", lambda phone, msg, event_type="text": sent_msgs.append((phone, msg, event_type)) or {"ok": True})

    wh._handle_incoming_message("9820471935", "2x aashirvaad atta, nonexistentunicornitem")
    assert len(sent_msgs) == 1
    assert sent_msgs[0][2] == "list_match_reply"
    assert "Aashirvaad Atta 5kg" in sent_msgs[0][1]
    assert "Rs.520" in sent_msgs[0][1]
    assert "nonexistentunicornitem" in sent_msgs[0][1]


def test_whatsapp_verify_fails_when_account_missing(monkeypatch):
    import routes.whatsapp_webhook as wh

    sent_msgs = []
    consumed = {"n": 0}
    monkeypatch.setattr(wh, "log_whatsapp_message", lambda *a, **kw: None)
    monkeypatch.setattr(
        wh,
        "get_active_verification_by_link_token",
        lambda tok: {"id": 55, "account_key": "email_deadbeef", "target": "9820471935"},
    )
    monkeypatch.setattr(wh, "bind_verified_phone", lambda acct, sender: None)
    monkeypatch.setattr(wh, "consume_verification_code", lambda cid: consumed.update({"n": consumed["n"] + 1}) or True)
    monkeypatch.setattr(wh, "send_text", lambda phone, msg, event_type="text": sent_msgs.append((phone, msg, event_type)) or {"ok": True})

    wh._handle_incoming_message("9820471935", "VERIFY-ABC234")
    assert consumed["n"] == 0
    assert sent_msgs[0][2] == "verify_failed"


def test_phone_verification_status_recovers_promoted_email_account(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import database
    import db_auth_whatsapp
    import routes.auth_v2 as auth_v2

    def fake_decode(tok):
        return {"role": "customer", "phone": "email_abc123", "email": "user@gmail.com", "tv": 2}

    monkeypatch.setattr(database, "get_customer", lambda phone: None)
    monkeypatch.setattr(
        db_auth_whatsapp,
        "get_customer_by_email_ci",
        lambda email: {
            "phone": "9820471935",
            "name": "Test User",
            "email": "user@gmail.com",
            "email_verified": True,
            "phone_verified": True,
            "whatsapp_opt_in": True,
            "token_version": 2,
        },
    )
    monkeypatch.setattr(auth_v2, "get_customer_by_email_ci", db_auth_whatsapp.get_customer_by_email_ci)

    app = FastAPI()
    app.include_router(
        auth_v2.build_auth_v2_router(
            check_rate_limit=lambda *a, **kw: None,
            create_access_token=lambda payload, delta: f"jwt:{payload['phone']}",
            get_current_customer=lambda: None,
            decode_customer_jwt=fake_decode,
        )
    )
    client = TestClient(app)
    r = client.get("/api/auth/phone/verification-status", headers={"Authorization": "Bearer old-email-jwt"})
    assert r.status_code == 200
    body = r.json()
    assert body["phone_verified"] is True
    assert body["phone"] == "9820471935"
    assert body["access_token"] == "jwt:9820471935"


def test_get_all_customers_includes_verification_and_opt_in_columns():
    import inspect
    import database
    src = inspect.getsource(database.get_all_customers)
    for col in ("email", "email_verified", "phone_verified", "whatsapp_opt_in"):
        assert col in src


def test_owner_only_mode_skips_customer_alerts_and_formats_phone(monkeypatch):
    import services.whatsapp as wa

    monkeypatch.setenv("WHATSAPP_PROVIDER", "mbg")
    monkeypatch.setenv("WHATSAPP_API_KEY", "test-key")
    monkeypatch.setenv("ADMIN_WHATSAPP_PHONE", "9820471935")
    monkeypatch.setenv("WHATSAPP_TPL_ADMIN_NEW_ORDER", "kgs_admin_new_order")
    monkeypatch.delenv("WHATSAPP_CUSTOMER_ALERTS", raising=False)

    # Customer alerts are OFF by default (owner-only mode)
    cust_res = wa.notify_customer_order_event("9820471935", "205", "placed", 837.0)
    assert cust_res["skipped"] is True
    assert cust_res["reason"] == "customer_alerts_disabled"

    # Owner template sends clean "phone - Verified" without nested parens
    captured = {}
    monkeypatch.setattr(wa, "send_template", lambda to, tpl, params, event_type="template", sender_name=None: captured.update({"to": to, "tpl": tpl, "params": params}) or {"ok": True})
    wa.notify_admin_new_order("205", "Aditya", "8828460383", [{"quantity": 1, "name": "Atta"}], 837.0, "cod", "pickup", None, False)
    assert captured["tpl"] == "kgs_admin_new_order"
    assert captured["params"][2] == "8828460383 - Unverified"
