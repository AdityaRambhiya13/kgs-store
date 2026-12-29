"""Human-in-the-loop AI Decision & Proposal Engine.

Safety contract:
- AI tools ONLY create pending proposals in `ai_proposals` — never mutate live data directly.
- Every product update is validated through Pydantic `ProductUpdate`.
- Admin clicks Approve -> executes atomically, logs to `admin_audit_logs`, and for product
  batches reuses `apply_jarvis_batch` so 1-tap Undo works automatically.
"""
from typing import Any, Dict, List

from pydantic import ValidationError

from database import (
    apply_jarvis_batch,
    get_all_products,
    get_customer,
    get_order_by_token,
    log_admin_audit,
    mark_delivered,
    restore_order_stock,
    update_order_status,
)
from db_ai_agent import claim_proposal, create_proposal, get_proposal, resolve_proposal
from models import ProductUpdate
from services.phone_validation import normalize_indian_phone
from services.whatsapp import notify_customer_order_event, send_text

ALLOWED_ORDER_STATUSES = {"Processing", "Ready for Pickup", "Delivered", "Cancelled"}
ALLOWED_TRANSITIONS = {
    "Processing": {"Ready for Pickup", "Cancelled"},
    "Ready for Pickup": {"Delivered", "Cancelled"},
    "Delivered": set(),
    "Cancelled": set(),
}


def _validate_order_transition(order: dict, new_status: str) -> str:
    """Return an error message if transition violates order state/payment/OTP rules, else empty string."""
    current = str(order.get("status") or "Processing")
    if current == new_status:
        return f"Order #{order.get('token')} is already '{new_status}'."
    if new_status not in ALLOWED_TRANSITIONS.get(current, set()):
        return f"Cannot transition order from '{current}' to '{new_status}'."
    if new_status in ("Ready for Pickup", "Delivered") and str(order.get("payment_method") or "").lower() == "upi" and str(order.get("payment_status") or "").lower() != "paid":
        return "UPI payment must be confirmed before marking this order ready or delivered."
    if new_status == "Delivered" and str(order.get("delivery_type") or "pickup").lower() == "delivery":
        return "Delivery orders require customer OTP verification and must be marked Delivered in the Orders tab."
    return ""


def propose_product_updates(changes: List[Dict[str, Any]], reason: str = "") -> dict:
    """Validate and queue a batch of product price/stock/visibility updates for admin approval."""
    if not isinstance(changes, list) or not changes:
        return {"error": "Provide a non-empty list of product changes."}
    if len(changes) > 50:
        return {"error": "Maximum 50 products per proposal."}

    products_by_id = {int(p["id"]): p for p in get_all_products()}
    validated_changes = []
    preview_rows = []

    for item in changes:
        if not isinstance(item, dict) or "product_id" not in item:
            return {"error": "Each change must include product_id and fields to update."}
        try:
            pid = int(item["product_id"])
        except (TypeError, ValueError):
            return {"error": f"Invalid product_id: {item.get('product_id')}"}
        prod = products_by_id.get(pid)
        if not prod:
            return {"error": f"Product #{pid} not found."}

        raw_updates = {k: v for k, v in item.items() if k != "product_id"}
        if not raw_updates:
            return {"error": f"No update fields supplied for product #{pid}."}

        try:
            clean_updates = ProductUpdate(**raw_updates).model_dump(exclude_unset=True)
        except ValidationError as exc:
            return {"error": f"Invalid update for Product #{pid}: {exc.errors()[0].get('msg', 'invalid field')}"}

        if not clean_updates:
            return {"error": f"No valid fields for product #{pid}."}

        field_diffs = []
        before_map = {}
        for field, after_val in clean_updates.items():
            before_val = prod.get(field)
            before_map[field] = before_val
            field_diffs.append({"field": field, "before": before_val, "after": after_val})

        validated_changes.append({
            "product_id": pid,
            "name": prod.get("name", f"Product #{pid}"),
            "before": before_map,
            "after": clean_updates,
        })
        preview_rows.append({
            "product_id": pid,
            "name": prod.get("name", f"Product #{pid}"),
            "diffs": field_diffs,
        })

    title = f"Update {len(validated_changes)} product{'s' if len(validated_changes) != 1 else ''}"
    proposal = create_proposal(
        action_type="product_update_batch",
        title=title,
        reason=reason or "Requested via AI Store Analyst",
        payload={"changes": validated_changes},
        preview={"rows": preview_rows},
    )
    return {
        "proposed": True,
        "proposal_id": proposal["id"],
        "status": "pending",
        "title": title,
        "preview": preview_rows,
        "note": "Queued for admin approval. No live data was changed yet.",
    }


def propose_order_status_change(order_token: str, new_status: str, reason: str = "") -> dict:
    """Validate and queue an order status transition for admin approval."""
    tok = str(order_token or "").strip().lstrip("#")
    status_clean = str(new_status or "").strip()
    if status_clean not in ALLOWED_ORDER_STATUSES:
        return {"error": f"Status must be one of: {', '.join(sorted(ALLOWED_ORDER_STATUSES))}."}
    order = get_order_by_token(tok)
    if not order:
        return {"error": f"Order #{tok} not found."}
    current = str(order.get("status") or "")
    rule_err = _validate_order_transition(order, status_clean)
    if rule_err:
        return {"error": rule_err}

    title = f"Order #{tok}: {current} → {status_clean}"
    proposal = create_proposal(
        action_type="order_status_update",
        title=title,
        reason=reason or "Requested via AI Store Analyst",
        payload={"token": tok, "new_status": status_clean, "expected_status": current},
        preview={"token": tok, "from": current, "to": status_clean, "total": order.get("total")},
    )
    return {
        "proposed": True,
        "proposal_id": proposal["id"],
        "status": "pending",
        "title": title,
        "note": "Queued for admin approval. No live data was changed yet.",
    }


def propose_whatsapp_nudge(phone: str, message: str, reason: str = "") -> dict:
    """Queue a single customer WhatsApp message for admin approval (respects opt-in)."""
    clean_phone = normalize_indian_phone(phone)
    clean_msg = str(message or "").strip()[:800]
    if len(clean_phone) != 10:
        return {"error": "Provide a valid 10-digit Indian phone number."}
    if not clean_msg:
        return {"error": "Message cannot be empty."}
    cust = get_customer(clean_phone)
    if cust and not cust.get("whatsapp_opt_in", True):
        return {"error": f"Customer {clean_phone} has opted out of promotional WhatsApp messages."}

    title = f"WhatsApp → {clean_phone[-4:].rjust(10, '*')}"
    proposal = create_proposal(
        action_type="whatsapp_nudge",
        title=title,
        reason=reason or "Requested via AI Store Analyst",
        payload={"phone": clean_phone, "message": clean_msg},
        preview={"phone_masked": clean_phone[-4:].rjust(10, "*"), "message": clean_msg},
    )
    return {
        "proposed": True,
        "proposal_id": proposal["id"],
        "status": "pending",
        "title": title,
        "note": "Queued for admin approval. No message was sent yet.",
    }


def approve_and_execute_proposal(proposal_id: int) -> dict:
    """Claim a pending proposal atomically, execute it once, and record final outcome."""
    prop = claim_proposal(proposal_id)
    if not prop:
        existing = get_proposal(proposal_id)
        if not existing:
            return {"ok": False, "error": "Proposal not found."}
        return {"ok": False, "error": f"Proposal already {existing['status']}."}

    atype = prop["action_type"]
    payload = prop.get("payload") or {}
    result: dict = {}

    if atype == "product_update_batch":
        changes = payload.get("changes") or []
        log = apply_jarvis_batch(
            command_text=f"AI Proposal #{proposal_id}: {prop['reason']}",
            language="en",
            action_type="ai_proposal",
            summary=prop["title"],
            changes=changes,
        )
        if not log:
            resolved = resolve_proposal(proposal_id, "failed", {"error": "Batch apply failed"})
            return {"ok": False, "error": "Failed to apply product batch.", "proposal": resolved}
        result = {"jarvis_log_id": log.get("id"), "updated_count": len(changes)}

    elif atype == "order_status_update":
        tok = payload.get("token", "")
        new_status = payload.get("new_status", "")
        expected = payload.get("expected_status")
        order = get_order_by_token(tok)
        if not order:
            resolved = resolve_proposal(proposal_id, "failed", {"error": "Order disappeared"})
            return {"ok": False, "error": f"Order #{tok} not found.", "proposal": resolved}
        rule_err = _validate_order_transition(order, new_status)
        if rule_err:
            resolved = resolve_proposal(proposal_id, "failed", {"error": rule_err})
            return {"ok": False, "error": rule_err, "proposal": resolved}
        if new_status == "Delivered":
            ok = mark_delivered(tok, expected_status=expected)
        else:
            ok = update_order_status(tok, new_status, expected_status=expected)
        if not ok:
            resolved = resolve_proposal(proposal_id, "failed", {"error": "Status changed before approval"})
            return {"ok": False, "error": "Order status changed before approval; please re-check.", "proposal": resolved}
        if new_status == "Cancelled":
            restore_order_stock(tok)
        cust_phone = str(order.get("phone") or "")
        if cust_phone and not cust_phone.startswith("email_"):
            event_map = {"Ready for Pickup": "ready", "Delivered": "delivered", "Cancelled": "cancelled"}
            if new_status in event_map:
                notify_customer_order_event(cust_phone, tok, event_map[new_status], float(order.get("total") or 0), order.get("delivery_type", "pickup"))
        result = {"token": tok, "new_status": new_status}

    elif atype == "whatsapp_nudge":
        phone = payload.get("phone", "")
        msg = payload.get("message", "")
        cust = get_customer(phone)
        if cust and not cust.get("whatsapp_opt_in", True):
            err = f"Customer {phone} has opted out of promotional WhatsApp messages."
            resolved = resolve_proposal(proposal_id, "failed", {"error": err})
            return {"ok": False, "error": err, "proposal": resolved}
        wa_res = send_text(phone, msg, event_type="ai_approved_nudge")
        if not wa_res.get("ok"):
            resolved = resolve_proposal(proposal_id, "failed", wa_res)
            return {"ok": False, "error": wa_res.get("error") or wa_res.get("reason") or "WhatsApp send failed.", "proposal": resolved}
        result = {"whatsapp": "sent"}

    else:
        err = f"Unsupported action_type: {atype}"
        resolved = resolve_proposal(proposal_id, "failed", {"error": err})
        return {"ok": False, "error": err, "proposal": resolved}

    resolved = resolve_proposal(proposal_id, "executed", result)
    log_admin_audit("ai_proposal_approve", atype, str(proposal_id), {"title": prop["title"], "result": result})
    return {"ok": True, "proposal": resolved, "result": result}


def reject_proposal(proposal_id: int) -> dict:
    resolved = resolve_proposal(proposal_id, "rejected", {"rejected_by": "admin"}, allowed_statuses=("pending",))
    if not resolved:
        existing = get_proposal(proposal_id)
        if not existing:
            return {"ok": False, "error": "Proposal not found."}
        return {"ok": False, "error": f"Proposal already {existing['status']}."}
    log_admin_audit("ai_proposal_reject", resolved["action_type"], str(proposal_id), {"title": resolved["title"]})
    return {"ok": True, "proposal": resolved}
