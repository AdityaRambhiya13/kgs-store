"""Modular multi-step tool-calling AI Store Analyst backed by Gemini REST API.

Zero-hallucination design:
- Python/SQL computes every count, sum, margin, and lookup directly from Postgres.
- The LLM only selects read-only tools (plus durable store-rule memory) and explains exact results.
- Multi-turn conversation history and learned store rules persist in PostgreSQL.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from database import (
    get_admin_audit_logs,
    get_all_customers,
    get_all_orders,
    get_all_products,
    get_analytics_summary,
    get_favorites,
    get_jarvis_logs,
    get_orders_by_phone,
    get_smart_reorder_reminders,
)
from db_ai_agent import (
    add_store_rule,
    append_ai_message,
    create_conversation,
    get_conversation,
    get_conversation_messages,
    get_recent_whatsapp_logs,
    list_store_rules,
)
from db_auth_whatsapp import get_whatsapp_stats
from services.ai_actions import (
    propose_order_status_change,
    propose_product_updates,
    propose_whatsapp_nudge,
)
from services.ai_research import (
    fetch_paper_details,
    get_growth_diagnostics,
    log_growth_experiment,
    search_research_papers,
)
from services.ai_security import run_security_audit
from services.whatsapp import get_whatsapp_config

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
MAX_TOOL_STEPS = 7
MAX_HISTORY_TURNS = 16


def get_ai_config() -> dict:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return {
        "configured": bool(api_key),
        "api_key": api_key,
        "model": model,
        "tools": [t["name"] for t in TOOL_DECLARATIONS],
    }


def _parse_order_items(order: dict) -> list:
    raw = order.get("items") or order.get("items_json") or []
    if isinstance(raw, list):
        return raw
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _slim_order(order: dict) -> dict:
    items = _parse_order_items(order)
    return {
        "token": order.get("token"),
        "status": order.get("status"),
        "payment_method": order.get("payment_method"),
        "payment_status": order.get("payment_status"),
        "payment_ref": order.get("payment_ref") or "",
        "delivery_type": order.get("delivery_type"),
        "delivery_slot": order.get("delivery_slot") or "",
        "total": round(float(order.get("total") or 0), 2),
        "phone": order.get("phone"),
        "timestamp": str(order.get("timestamp") or ""),
        "items": [
            {"name": i.get("name", ""), "qty": i.get("quantity", 1), "price": i.get("price", 0)}
            for i in items[:10]
        ],
    }


def _parse_ts_ist(raw: Any) -> Optional[datetime]:
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except Exception:
        return None


# ── Tool Implementations (exact Postgres data, zero LLM math) ───

def _tool_get_sales_summary(days: int = 7) -> dict:
    safe_days = max(1, min(int(days or 7), 365))
    summary = get_analytics_summary(days=safe_days)
    # Also compute exact yesterday vs today comparison
    orders = get_all_orders()
    now_ist = datetime.now(IST)
    today_date = now_ist.date()
    yest_date = today_date - timedelta(days=1)
    yest_rev = 0.0
    yest_cnt = 0
    for o in orders:
        if str(o.get("status") or "").lower() == "cancelled":
            continue
        dt = _parse_ts_ist(o.get("timestamp"))
        if dt and dt.date() == yest_date:
            yest_rev += float(o.get("total") or 0)
            yest_cnt += 1
    summary["yesterday_revenue"] = round(yest_rev, 2)
    summary["yesterday_orders"] = yest_cnt
    summary["today_date_ist"] = str(today_date)
    return summary


def _tool_search_orders(
    status: str = "",
    payment_status: str = "",
    phone: str = "",
    token: str = "",
    days: int = 30,
    limit: int = 15,
) -> dict:
    safe_days = max(1, min(int(days or 30), 365))
    safe_limit = max(1, min(int(limit or 15), 40))
    cutoff = datetime.now(IST) - timedelta(days=safe_days)

    status_f = str(status or "").strip().lower()
    pay_f = str(payment_status or "").strip().lower()
    phone_f = str(phone or "").strip()
    token_f = str(token or "").strip().lstrip("#")

    matched = []
    for o in get_all_orders():
        if token_f and str(o.get("token") or "") != token_f:
            continue
        if phone_f and phone_f not in str(o.get("phone") or ""):
            continue
        if status_f and str(o.get("status") or "").lower() != status_f:
            continue
        if pay_f and str(o.get("payment_status") or "").lower() != pay_f:
            continue
        if not token_f:
            dt = _parse_ts_ist(o.get("timestamp"))
            if dt is None or dt < cutoff:
                continue
        matched.append(_slim_order(o))

    total_sum = round(sum(m["total"] for m in matched if str(m["status"]).lower() != "cancelled"), 2)
    return {
        "matched_count": len(matched),
        "non_cancelled_total_rs": total_sum,
        "orders": matched[:safe_limit],
    }


def _tool_get_customer_360(query: str) -> dict:
    q = str(query or "").strip().lower()
    if not q:
        return {"error": "Provide a customer name, phone, or email."}
    customers = get_all_customers()
    hits = [
        c for c in customers
        if q in str(c.get("name") or "").lower()
        or q in str(c.get("phone") or "").lower()
        or q in str(c.get("email") or "").lower()
    ][:5]
    if not hits:
        return {"matched_count": 0, "customers": []}

    profiles = []
    for c in hits:
        phone = str(c.get("phone") or "")
        orders = get_orders_by_phone(phone)
        valid = [o for o in orders if str(o.get("status") or "").lower() != "cancelled"]
        spend = round(sum(float(o.get("total") or 0) for o in valid), 2)
        fav_ids = get_favorites(phone) if phone else []
        profiles.append({
            "name": c.get("name") or "Unnamed",
            "phone": phone,
            "email": c.get("email") or "",
            "phone_verified": bool(c.get("phone_verified")),
            "email_verified": bool(c.get("email_verified")),
            "whatsapp_opt_in": bool(c.get("whatsapp_opt_in", True)),
            "created_at": str(c.get("created_at") or ""),
            "total_orders": len(orders),
            "valid_orders": len(valid),
            "lifetime_spend_rs": spend,
            "favorites_count": len(fav_ids),
            "recent_orders": [_slim_order(o) for o in orders[:5]],
        })
    return {"matched_count": len(profiles), "customers": profiles}


def _tool_search_products(
    query: str = "",
    category: str = "",
    out_of_stock_only: bool = False,
    hidden_only: bool = False,
    limit: int = 25,
) -> dict:
    safe_limit = max(1, min(int(limit or 25), 50))
    q = str(query or "").strip().lower()
    cat = str(category or "").strip().lower()
    all_prods = get_all_products()

    hits = []
    for p in all_prods:
        if out_of_stock_only and bool(p.get("in_stock", True)):
            continue
        if hidden_only and bool(p.get("is_visible", True)):
            continue
        if cat and cat not in str(p.get("category") or "").lower():
            continue
        if q:
            hay = f"{p.get('name', '')} {p.get('base_name', '')} {p.get('category', '')} {p.get('sub_category', '')}".lower()
            if not all(tok in hay for tok in q.split()):
                continue
        hits.append({
            "id": p.get("id"),
            "name": p.get("name"),
            "price": p.get("price"),
            "mrp": p.get("mrp"),
            "category": p.get("category"),
            "unit": p.get("unit"),
            "in_stock": bool(p.get("in_stock", True)),
            "is_visible": bool(p.get("is_visible", True)),
            "stock_qty": p.get("stock_qty"),
        })

    return {"total_catalog_count": len(all_prods), "matched_count": len(hits), "products": hits[:safe_limit]}


def _tool_get_reorder_opportunities(limit: int = 12) -> dict:
    safe_limit = max(1, min(int(limit or 12), 25))
    opportunities = []
    for c in get_all_customers():
        phone = str(c.get("phone") or "")
        if not phone or phone.startswith("email_"):
            continue
        reminders = get_smart_reorder_reminders(phone, limit=3)
        if reminders:
            opportunities.append({
                "name": c.get("name") or "Customer",
                "phone": phone,
                "whatsapp_opt_in": bool(c.get("whatsapp_opt_in", True)),
                "items_due": [r.get("name", "") for r in reminders[:3]],
            })
        if len(opportunities) >= safe_limit:
            break
    return {"count": len(opportunities), "customers_due": opportunities}


def _tool_get_audit_history(limit: int = 20, kind: str = "all") -> dict:
    safe_limit = max(1, min(int(limit or 20), 40))
    kind_f = str(kind or "all").strip().lower()
    result: dict = {}
    if kind_f in ("all", "admin"):
        result["admin_audit_logs"] = [
            {
                "id": r.get("id"),
                "actor": r.get("actor"),
                "action": r.get("action"),
                "entity_type": r.get("entity_type"),
                "entity_id": r.get("entity_id"),
                "details": r.get("details"),
                "created_at": str(r.get("created_at") or ""),
            }
            for r in get_admin_audit_logs(limit=safe_limit)
        ]
    if kind_f in ("all", "jarvis"):
        result["jarvis_action_logs"] = [
            {
                "id": r.get("id"),
                "summary": r.get("summary"),
                "command_text": r.get("command_text"),
                "status": r.get("status"),
                "changes_count": len(r.get("changes") or []),
                "created_at": str(r.get("created_at") or ""),
            }
            for r in get_jarvis_logs(limit=safe_limit)
        ]
    return result


def _tool_get_whatsapp_status_and_logs(limit: int = 15) -> dict:
    cfg = get_whatsapp_config()
    stats = get_whatsapp_stats()
    logs = get_recent_whatsapp_logs(limit=limit)
    return {
        "provider": cfg["provider"],
        "api_configured": cfg["enabled"],
        "admin_phone_configured": bool(cfg["admin_phone"]),
        "templates_configured": {
            "admin_new_order": bool(cfg["tpl_admin_new_order"]),
            "order_placed": bool(cfg["tpl_order_placed"]),
            "order_ready": bool(cfg["tpl_order_ready"]),
            "order_delivered": bool(cfg["tpl_order_delivered"]),
            "order_cancelled": bool(cfg["tpl_order_cancelled"]),
        },
        "stats": stats,
        "recent_logs": logs,
    }


def _tool_save_store_rule(rule_text: str) -> dict:
    saved = add_store_rule(rule_text)
    return {"saved": True, "rule": saved}


TOOL_REGISTRY: Dict[str, Callable[..., dict]] = {
    "get_sales_summary": _tool_get_sales_summary,
    "search_orders": _tool_search_orders,
    "get_customer_360": _tool_get_customer_360,
    "search_products": _tool_search_products,
    "get_reorder_opportunities": _tool_get_reorder_opportunities,
    "get_audit_history": _tool_get_audit_history,
    "get_whatsapp_status_and_logs": _tool_get_whatsapp_status_and_logs,
    "save_store_rule": _tool_save_store_rule,
    # Phase 2: Human-in-the-loop proposals, Security Sentinel, Research & Growth
    "propose_product_updates": propose_product_updates,
    "propose_order_status_change": propose_order_status_change,
    "propose_whatsapp_nudge": propose_whatsapp_nudge,
    "run_security_audit": run_security_audit,
    "search_research_papers": search_research_papers,
    "fetch_paper_details": fetch_paper_details,
    "get_growth_diagnostics": get_growth_diagnostics,
    "log_growth_experiment": log_growth_experiment,
}

TOOL_DECLARATIONS = [
    {
        "name": "get_sales_summary",
        "description": "Get exact revenue, order counts (today, yesterday, and period), AOV, COD/UPI split, repeat customers, catalog stock counts, daily trend, and top-selling SKUs.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {"type": "INTEGER", "description": "Lookback period in days (1 to 365). Default 7."},
            },
        },
    },
    {
        "name": "search_orders",
        "description": "Search live orders by status, payment status (e.g. pending_verification, paid), customer phone, token number, or lookback days.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "status": {"type": "STRING", "description": "Optional status filter (processing, packed, ready, delivered, cancelled)."},
                "payment_status": {"type": "STRING", "description": "Optional payment status filter."},
                "phone": {"type": "STRING", "description": "Optional partial/full customer phone."},
                "token": {"type": "STRING", "description": "Optional exact order token number."},
                "days": {"type": "INTEGER", "description": "Lookback window in days (default 30)."},
                "limit": {"type": "INTEGER", "description": "Max orders returned (default 15, max 40)."},
            },
        },
    },
    {
        "name": "get_customer_360",
        "description": "Look up a customer profile by name, phone, or email with lifetime spend, order count, verification status, WhatsApp opt-in, and recent orders.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Customer name, phone number, or email fragment."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_products",
        "description": "Search the live product catalog by name/category, or list out-of-stock / hidden items.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Product name/keyword."},
                "category": {"type": "STRING", "description": "Category filter."},
                "out_of_stock_only": {"type": "BOOLEAN", "description": "Set true to list only out-of-stock items."},
                "hidden_only": {"type": "BOOLEAN", "description": "Set true to list only hidden items."},
                "limit": {"type": "INTEGER", "description": "Max items returned (default 25, max 50)."},
            },
        },
    },
    {
        "name": "get_reorder_opportunities",
        "description": "List customers who appear overdue to reorder recurring grocery items.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {"type": "INTEGER", "description": "Max customers to return (default 12)."},
            },
        },
    },
    {
        "name": "get_audit_history",
        "description": "Inspect recent admin audit events and Jarvis price/stock change logs (who changed what, when, and status).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "kind": {"type": "STRING", "description": "One of: all, admin, jarvis."},
                "limit": {"type": "INTEGER", "description": "Max entries (default 20)."},
            },
        },
    },
    {
        "name": "get_whatsapp_status_and_logs",
        "description": "Check WhatsApp Business API status, configured Meta templates, sent/failed counts, and recent delivery attempt logs.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {"type": "INTEGER", "description": "Max recent log rows (default 15)."},
            },
        },
    },
    {
        "name": "save_store_rule",
        "description": "Save a durable business rule, preference, or customer note into persistent store memory whenever the owner explicitly asks you to remember something.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "rule_text": {"type": "STRING", "description": "Short clear fact or rule to remember permanently."},
            },
            "required": ["rule_text"],
        },
    },
    {
        "name": "propose_product_updates",
        "description": "Propose price, MRP, stock, visibility, or name changes for one or more products. NEVER changes live data immediately — queues a preview for Admin to Approve or Reject.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "changes": {
                    "type": "ARRAY",
                    "description": "List of objects containing product_id plus updated fields (price, mrp, in_stock, is_visible, stock_qty, name).",
                    "items": {"type": "OBJECT"},
                },
                "reason": {"type": "STRING", "description": "Short reason for this proposal."},
            },
            "required": ["changes"],
        },
    },
    {
        "name": "propose_order_status_change",
        "description": "Propose updating an order's status following valid transitions (Processing → Ready for Pickup/Cancelled; Ready for Pickup → Delivered/Cancelled). Queues for Admin approval first. Note: unpaid UPI orders cannot be marked Ready/Delivered, and delivery orders must be marked Delivered via OTP in the Orders tab.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "order_token": {"type": "STRING", "description": "Order token number."},
                "new_status": {"type": "STRING", "description": "One of: Processing, Ready for Pickup, Delivered, Cancelled."},
                "reason": {"type": "STRING", "description": "Short explanation."},
            },
            "required": ["order_token", "new_status"],
        },
    },
    {
        "name": "propose_whatsapp_nudge",
        "description": "Propose sending a single WhatsApp message to an opted-in customer. Queues for Admin approval before sending.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "phone": {"type": "STRING", "description": "10-digit Indian phone number."},
                "message": {"type": "STRING", "description": "Message text to send."},
                "reason": {"type": "STRING", "description": "Short explanation."},
            },
            "required": ["phone", "message"],
        },
    },
    {
        "name": "run_security_audit",
        "description": "Scan live runtime config hygiene (without exposing secrets), duplicate UTR fraud, junk-phone orders, repeat cancellations, zero/steep-discount prices, OTP brute-force attempts, and delivery failures.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "search_research_papers",
        "description": "Search real verified peer-reviewed papers (OpenAlex) or preprints (arXiv) for e-commerce, quick-commerce, retention, pricing, SEO, or retail operations research.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Academic search topic."},
                "max_results": {"type": "INTEGER", "description": "1 to 10 (default 5)."},
                "source": {"type": "STRING", "description": "openalex (default) or arxiv."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch_paper_details",
        "description": "Fetch full verified abstract, citations, DOI, and open-access link for a paper returned by search_research_papers.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "identifier": {"type": "STRING", "description": "OpenAlex ID (e.g. W2741809807), DOI URL, or arXiv ID."},
                "source": {"type": "STRING", "description": "openalex or arxiv."},
            },
            "required": ["identifier"],
        },
    },
    {
        "name": "get_growth_diagnostics",
        "description": "Analyze KGS traffic, repeat purchase rate, AOV, peak ordering hours (IST), zero-order categories, out-of-stock misses, customer verification funnel, and existing growth experiments.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {"type": "INTEGER", "description": "Lookback period in days (default 30)."},
            },
        },
    },
    {
        "name": "log_growth_experiment",
        "description": "Save a testable growth experiment (with baseline, target metric, and verified DOI/citation if based on research).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {"type": "STRING"},
                "hypothesis": {"type": "STRING"},
                "metric_name": {"type": "STRING"},
                "baseline_value": {"type": "STRING"},
                "target_value": {"type": "STRING"},
                "source_citation": {"type": "STRING"},
            },
            "required": ["title", "hypothesis", "metric_name"],
        },
    },
]


def _build_system_prompt(rules: List[dict]) -> str:
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST (%A)")
    rules_block = (
        "\n".join(f"- {r['rule_text']}" for r in rules)
        if rules
        else "(No custom store rules saved yet.)"
    )
    return (
        "You are K — the principal AI Store Manager, Security Sentinel, Growth Consultant, and Research Analyst for Ketan General Stores (Dombivli, India).\n"
        f"Current date & time: {now_ist}.\n\n"
        "STRICT ACCURACY & SAFETY RULES:\n"
        "1. NEVER invent, estimate, or guess any number, order, customer, price, stock, log, or research paper. ALWAYS call tools first.\n"
        "2. Do NOT do mental arithmetic when a tool already gives totals/counts; copy exact values returned by tools.\n"
        "3. Cite specific IDs whenever available (e.g., Order #202, Product #41, Rs.1,260).\n"
        "4. If a tool returns empty results, say clearly that no matching records were found.\n"
        "5. Match the owner's language naturally (English, Hinglish, Hindi, or Marathi).\n"
        "6. Keep answers crisp, well-structured, and practical — like an experienced CEO advisor & shop manager.\n"
        "7. If the owner tells you to remember a lasting rule, supplier detail, or VIP customer note, call save_store_rule.\n"
        "8. ACTIONS ARE APPROVAL-GATED: when the owner asks to change prices/stock/orders or message a customer, use propose_product_updates / propose_order_status_change / propose_whatsapp_nudge and tell them to tap Approve in the Proposals tab (never claim a change is already live!).\n"
        "9. SECURITY AUDITS: use run_security_audit to inspect live posture & fraud anomalies. Never claim source code has zero bugs — remind the owner CI scanners (pip-audit, npm audit, Semgrep) handle code CVEs.\n"
        "10. RESEARCH & GAPS: when asked about research papers or increasing traffic, combine get_growth_diagnostics + search_research_papers + fetch_paper_details. ONLY cite real titles, authors, years, and DOIs/URLs returned by tools. Explicitly list: (a) Key findings, (b) Limitations & research gaps, (c) Concrete testable experiment for KGS (save via log_growth_experiment if requested).\n\n"
        "SAVED STORE MEMORY / RULES:\n"
        f"{rules_block}"
    )


def _call_gemini(cfg: dict, contents: list, system_prompt: str) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['model']}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "tools": [{"functionDeclarations": TOOL_DECLARATIONS}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1200},
    }
    resp = requests.post(
        url,
        headers={"x-goog-api-key": cfg["api_key"], "Content-Type": "application/json"},
        json=payload,
        timeout=25,
    )
    if not resp.ok:
        raise RuntimeError(f"Gemini API error ({resp.status_code}): {resp.text[:300]}")
    return resp.json()


def _extract_parts(gemini_resp: dict) -> Tuple[List[dict], List[dict]]:
    """Return (all_parts, function_calls) from first candidate."""
    cands = gemini_resp.get("candidates") or []
    if not cands:
        return [], []
    parts = ((cands[0].get("content") or {}).get("parts")) or []
    fcalls = [p["functionCall"] for p in parts if isinstance(p, dict) and "functionCall" in p]
    return parts, fcalls


def _execute_tool(name: str, args: dict) -> dict:
    fn = TOOL_REGISTRY.get(name)
    if not fn:
        return {"error": f"Unknown tool: {name}"}
    try:
        safe_args = args if isinstance(args, dict) else {}
        return fn(**safe_args)
    except TypeError as exc:
        return {"error": f"Invalid arguments for {name}: {exc}"}
    except Exception as exc:
        return {"error": f"Tool {name} failed: {exc}"}


def run_ai_analyst_turn(message: str, conversation_id: Optional[int] = None) -> dict:
    """Execute one full multi-step tool-calling conversation turn and persist memory."""
    clean_msg = str(message or "").strip()
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    cfg = get_ai_config()
    if not cfg["configured"]:
        return {
            "status": "not_configured",
            "conversation_id": conversation_id,
            "reply": (
                "GEMINI_API_KEY is not set in Railway yet. Open Google AI Studio "
                "(aistudio.google.com/apikey), click Create API Key, pick your existing "
                "KGS Google Cloud project, and add GEMINI_API_KEY in Railway → Variables."
            ),
            "tool_trace": [],
        }

    # Resolve or create conversation
    is_new_conv = False
    conv = get_conversation(conversation_id) if conversation_id else None
    if not conv:
        title = clean_msg[:48] + ("…" if len(clean_msg) > 48 else "")
        conv = create_conversation(title=title)
        is_new_conv = True
    conv_id = int(conv["id"])

    # Load prior history BEFORE running model turn; persist user message only once model responds cleanly
    prior_msgs = get_conversation_messages(conv_id, limit=MAX_HISTORY_TURNS)
    new_title = (clean_msg[:48] + ("…" if len(clean_msg) > 48 else "")) if is_new_conv else None

    rules = list_store_rules(limit=50)
    system_prompt = _build_system_prompt(rules)

    contents: List[dict] = []
    for m in prior_msgs:
        role = "model" if m.get("role") == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": str(m.get("content") or "")}]})
    contents.append({"role": "user", "parts": [{"text": clean_msg}]})

    tool_trace: List[dict] = []
    final_text = ""

    for _step in range(MAX_TOOL_STEPS):
        resp_json = _call_gemini(cfg, contents, system_prompt)
        parts, fcalls = _extract_parts(resp_json)
        if not fcalls:
            final_text = "\n".join(
                p.get("text", "")
                for p in parts
                if isinstance(p, dict) and p.get("text") and not p.get("thought")
            ).strip()
            break

        # Append the model's exact parts (preserving thought/functionCall structure)
        contents.append({"role": "model", "parts": parts})

        response_parts = []
        for fc in fcalls:
            tname = fc.get("name", "")
            targs = fc.get("args") or {}
            result = _execute_tool(tname, targs)
            tool_trace.append({
                "tool": tname,
                "args": targs,
                "ok": "error" not in result,
            })
            response_parts.append({
                "functionResponse": {
                    "name": tname,
                    "response": {"result": result},
                }
            })
        contents.append({"role": "user", "parts": response_parts})

    if not final_text:
        final_text = "I gathered the store records but hit the step limit before summarizing. Please narrow your question slightly."

    append_ai_message(conv_id, "user", clean_msg, update_title=new_title)
    saved_msg = append_ai_message(conv_id, "assistant", final_text, tool_trace=tool_trace)
    return {
        "status": "ok",
        "model": cfg["model"],
        "conversation_id": conv_id,
        "conversation_title": conv.get("title"),
        "message": saved_msg,
        "reply": final_text,
        "tool_trace": tool_trace,
    }
