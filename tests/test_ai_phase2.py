"""Unit tests for Phase 2 AI engines: actions, security sentinel, and research/growth."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

import services.ai_actions as ai_actions  # noqa: E402
import services.ai_research as ai_research  # noqa: E402
import services.ai_security as ai_security  # noqa: E402


def test_propose_product_updates_validates_and_queues(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        ai_actions,
        "get_all_products",
        lambda: [{"id": 10, "name": "Kaju 500Gm", "price": 500.0, "mrp": 550.0, "in_stock": True}],
    )

    def fake_create(action_type, title, reason, payload, preview):
        captured.update({"action_type": action_type, "title": title, "payload": payload, "preview": preview})
        return {"id": 99, "status": "pending"}

    monkeypatch.setattr(ai_actions, "create_proposal", fake_create)

    # Rejects negative price safely
    bad = ai_actions.propose_product_updates([{"product_id": 10, "price": -50}])
    assert "error" in bad

    # Queues valid change without mutating DB
    ok = ai_actions.propose_product_updates([{"product_id": 10, "price": 480}], reason="Festive offer")
    assert ok["proposed"] is True
    assert ok["proposal_id"] == 99
    assert captured["preview"]["rows"][0]["diffs"] == [{"field": "price", "before": 500.0, "after": 480.0}]


def test_approve_proposal_prevents_double_execute(monkeypatch):
    monkeypatch.setattr(ai_actions, "claim_proposal", lambda pid: None)
    monkeypatch.setattr(ai_actions, "get_proposal", lambda pid: {"id": pid, "status": "executed", "action_type": "product_update_batch"})
    res = ai_actions.approve_and_execute_proposal(5)
    assert res["ok"] is False
    assert "already executed" in res["error"]


def test_approve_product_proposal_uses_jarvis_batch(monkeypatch):
    monkeypatch.setattr(
        ai_actions,
        "claim_proposal",
        lambda pid: {
            "id": pid,
            "status": "executing",
            "action_type": "product_update_batch",
            "title": "Update 1 product",
            "reason": "Margin fix",
            "payload": {"changes": [{"product_id": 10, "name": "Kaju", "before": {"price": 500}, "after": {"price": 520}}]},
        },
    )
    monkeypatch.setattr(ai_actions, "apply_jarvis_batch", lambda **kw: {"id": 42})
    monkeypatch.setattr(ai_actions, "resolve_proposal", lambda pid, st, res=None, allowed_statuses=("pending", "executing"): {"id": pid, "status": st, "result": res})
    monkeypatch.setattr(ai_actions, "log_admin_audit", lambda *a, **kw: None)

    out = ai_actions.approve_and_execute_proposal(12)
    assert out["ok"] is True
    assert out["result"]["jarvis_log_id"] == 42


def test_order_proposal_enforces_transitions_upi_and_otp(monkeypatch):
    # Cannot revert Delivered -> Processing
    monkeypatch.setattr(ai_actions, "get_order_by_token", lambda tok: {"token": tok, "status": "Delivered", "payment_method": "cod", "payment_status": "cod", "delivery_type": "pickup"})
    res = ai_actions.propose_order_status_change("101", "Processing")
    assert "error" in res

    # Cannot mark unpaid UPI order Ready for Pickup
    monkeypatch.setattr(ai_actions, "get_order_by_token", lambda tok: {"token": tok, "status": "Processing", "payment_method": "upi", "payment_status": "pending", "delivery_type": "pickup"})
    res = ai_actions.propose_order_status_change("102", "Ready for Pickup")
    assert "error" in res

    # Cannot bypass Delivery OTP via AI proposal
    monkeypatch.setattr(ai_actions, "get_order_by_token", lambda tok: {"token": tok, "status": "Ready for Pickup", "payment_method": "cod", "payment_status": "cod", "delivery_type": "delivery"})
    res = ai_actions.propose_order_status_change("103", "Delivered")
    assert "error" in res


def test_whatsapp_nudge_rechecks_opt_in_at_approval(monkeypatch):
    sent = {"called": False}
    monkeypatch.setattr(
        ai_actions,
        "claim_proposal",
        lambda pid: {
            "id": pid,
            "status": "executing",
            "action_type": "whatsapp_nudge",
            "title": "WhatsApp nudge",
            "reason": "Reorder",
            "payload": {"phone": "9820471935", "message": "Hi!"},
        },
    )
    monkeypatch.setattr(ai_actions, "get_customer", lambda phone: {"phone": phone, "whatsapp_opt_in": False})
    monkeypatch.setattr(ai_actions, "send_text", lambda *a, **kw: sent.update({"called": True}))
    monkeypatch.setattr(ai_actions, "resolve_proposal", lambda pid, st, res=None, allowed_statuses=("pending", "executing"): {"id": pid, "status": st, "result": res})

    res = ai_actions.approve_and_execute_proposal(22)
    assert res["ok"] is False
    assert sent["called"] is False
    assert "opted out" in res["error"]


def test_stock_qty_allowed_in_jarvis_fields():
    import database
    assert "stock_qty" in database._ALLOWED_JARVIS_FIELDS


def test_security_audit_flags_anomalies_without_leaking_secrets(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "short-secret-value-xyz")
    monkeypatch.setenv("ADMIN_PASSWORD", "weak123")
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setattr(
        ai_security,
        "get_whatsapp_config",
        lambda: {"enabled": True, "app_secret": "", "tpl_admin_new_order": ""},
    )
    monkeypatch.setattr(
        ai_security,
        "get_all_orders",
        lambda: [
            {"token": "1", "phone": "9999999999", "status": "Cancelled", "payment_method": "upi", "payment_status": "pending", "payment_ref": "UTR123"},
            {"token": "2", "phone": "9999999999", "status": "Cancelled", "payment_method": "upi", "payment_status": "pending", "payment_ref": "UTR123"},
            {"token": "3", "phone": "9999999999", "status": "Cancelled", "payment_method": "cod", "payment_status": "pending", "payment_ref": ""},
        ],
    )
    monkeypatch.setattr(
        ai_security,
        "get_all_products",
        lambda: [{"id": 7, "name": "Bad Item", "price": 0, "mrp": 100}],
    )
    monkeypatch.setattr(ai_security, "get_high_attempt_verifications", lambda **kw: [{"id": 1}])
    monkeypatch.setattr(ai_security, "get_recent_whatsapp_logs", lambda **kw: [])
    monkeypatch.setattr(ai_security, "get_jarvis_logs", lambda **kw: [])

    report = ai_security.run_security_audit()
    # Must NEVER expose actual env secret values
    serialized = str(report)
    assert "short-secret-value-xyz" not in serialized
    assert "weak123" not in serialized
    assert report["summary_counts"]["CRITICAL"] >= 1
    assert report["summary_counts"]["HIGH"] >= 3
    titles = {f["title"] for f in report["findings"]}
    assert "Duplicate UPI UTR reference detected" in titles
    assert "Zero or negative product prices found" in titles
    assert "Repeat order cancellation pattern" in titles


def test_openalex_abstract_reconstruction():
    inv = {"Quick": [0], "commerce": [1], "improves": [2], "retention": [3], "significantly.": [4]}
    assert ai_research.reconstruct_openalex_abstract(inv) == "Quick commerce improves retention significantly."


def test_arxiv_atom_parser():
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/2501.12345v1</id>
        <published>2025-01-15T00:00:00Z</published>
        <title>Hyperlocal Grocery Demand Forecasting</title>
        <summary>We evaluate demand models across 200 dark stores.</summary>
        <author><name>A. Sharma</name></author>
      </entry>
    </feed>"""
    papers = ai_research.parse_arxiv_atom(sample_xml)
    assert len(papers) == 1
    assert papers[0]["id"] == "2501.12345v1"
    assert papers[0]["year"] == 2025
    assert papers[0]["authors"] == ["A. Sharma"]
    assert "200 dark stores" in papers[0]["abstract"]


def test_growth_diagnostics_metrics(monkeypatch):
    import json
    from datetime import datetime, timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    recent_ts = (datetime.now(ist) - timedelta(days=1)).isoformat()
    old_ts = (datetime.now(ist) - timedelta(days=90)).isoformat()

    monkeypatch.setattr(
        ai_research,
        "get_analytics_summary",
        lambda days=30: {"total_revenue": 5000, "valid_orders": 5, "aov": 1000, "customers": {"unique": 4, "repeat": 2}},
    )
    monkeypatch.setattr(
        ai_research,
        "get_all_orders",
        lambda: [
            {"status": "Delivered", "timestamp": recent_ts, "items_json": json.dumps([{"product_id": 1, "quantity": 2}, {"product_id": "bad", "quantity": 1}])},
            {"status": "Delivered", "timestamp": old_ts, "items_json": json.dumps([{"product_id": 2, "quantity": 5}])},
        ],
    )
    monkeypatch.setattr(
        ai_research,
        "get_all_products",
        lambda: [
            {"id": 1, "name": "Atta", "category": "Grains", "in_stock": True, "is_visible": True},
            {"id": 2, "name": "Soap", "category": "Cleaning", "in_stock": False, "is_visible": True},
        ],
    )
    monkeypatch.setattr(
        ai_research,
        "get_all_customers",
        lambda: [{"phone": "9820471935", "phone_verified": True, "whatsapp_opt_in": True}],
    )
    monkeypatch.setattr(ai_research, "list_growth_experiments", lambda limit=10: [])

    diag = ai_research.get_growth_diagnostics(30)
    assert diag["repeat_rate_pct"] == 50.0
    assert diag["out_of_stock_visible_count"] == 1
    assert diag["zero_order_categories"] == ["Cleaning"]
    assert diag["customer_funnel"]["verified_phones"] == 1
