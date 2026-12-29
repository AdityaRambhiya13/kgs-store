"""Unit tests for the modular tool-calling AI Store Analyst (no live DB or network needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

import services.ai_agent as ai_agent  # noqa: E402


def test_ai_config_disabled_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = ai_agent.run_ai_analyst_turn("How are sales today?")
    assert res["status"] == "not_configured"
    assert "GEMINI_API_KEY" in res["reply"]
    assert res["tool_trace"] == []


def test_tool_declarations_match_registry():
    decl_names = {t["name"] for t in ai_agent.TOOL_DECLARATIONS}
    assert decl_names == set(ai_agent.TOOL_REGISTRY.keys())
    assert "get_sales_summary" in decl_names
    assert "search_orders" in decl_names
    assert "get_customer_360" in decl_names
    assert "save_store_rule" in decl_names


def test_multistep_tool_calling_loop(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    saved = []

    monkeypatch.setattr(ai_agent, "get_conversation", lambda cid: {"id": 7, "title": "Sales"})
    monkeypatch.setattr(ai_agent, "get_conversation_messages", lambda cid, limit=16: [])
    monkeypatch.setattr(ai_agent, "list_store_rules", lambda limit=50: [{"rule_text": "Free delivery above Rs.500"}])

    def fake_append(conv_id, role, content, tool_trace=None, update_title=None):
        rec = {"id": len(saved) + 1, "conversation_id": conv_id, "role": role, "content": content, "tool_trace": tool_trace or []}
        saved.append(rec)
        return rec

    monkeypatch.setattr(ai_agent, "append_ai_message", fake_append)
    monkeypatch.setattr(
        ai_agent,
        "get_analytics_summary",
        lambda days=7: {"today_revenue": 1260.0, "today_orders": 1, "period_days": days},
    )
    monkeypatch.setattr(ai_agent, "get_all_orders", lambda: [])

    calls = {"n": 0}

    def fake_gemini(cfg, contents, system_prompt):
        assert "Free delivery above Rs.500" in system_prompt
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"functionCall": {"name": "get_sales_summary", "args": {"days": 7}}}
                            ]
                        }
                    }
                ]
            }
        # Second turn must receive the exact tool result
        last_parts = contents[-1]["parts"]
        assert last_parts[0]["functionResponse"]["name"] == "get_sales_summary"
        assert last_parts[0]["functionResponse"]["response"]["result"]["today_revenue"] == 1260.0
        return {
            "candidates": [
                {"content": {"parts": [{"text": "Today you have 1 order totaling Rs.1,260."}]}}
            ]
        }

    monkeypatch.setattr(ai_agent, "_call_gemini", fake_gemini)

    res = ai_agent.run_ai_analyst_turn("How are today's sales?", conversation_id=7)
    assert res["status"] == "ok"
    assert res["conversation_id"] == 7
    assert "1,260" in res["reply"]
    assert res["tool_trace"] == [{"tool": "get_sales_summary", "args": {"days": 7}, "ok": True}]
    assert len(saved) == 2


def test_unknown_tool_returns_error_dict():
    out = ai_agent._execute_tool("nonexistent_tool", {})
    assert "error" in out


def test_search_products_filters(monkeypatch):
    monkeypatch.setattr(
        ai_agent,
        "get_all_products",
        lambda: [
            {"id": 1, "name": "Kaju 500Gm", "price": 500, "mrp": 550, "category": "Dry Fruits", "in_stock": True, "is_visible": True},
            {"id": 2, "name": "Amul Butter", "price": 58, "mrp": 60, "category": "Dairy", "in_stock": False, "is_visible": True},
        ],
    )
    oos = ai_agent._tool_search_products(out_of_stock_only=True)
    assert oos["matched_count"] == 1
    assert oos["products"][0]["name"] == "Amul Butter"


def test_ai_skips_gemini_thought_parts_and_uses_header_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gemini-key")
    monkeypatch.setattr(ai_agent, "get_conversation", lambda cid: {"id": 9, "title": "Test"})
    monkeypatch.setattr(ai_agent, "get_conversation_messages", lambda cid, limit=16: [])
    monkeypatch.setattr(ai_agent, "list_store_rules", lambda limit=50: [])
    saved = []
    monkeypatch.setattr(
        ai_agent,
        "append_ai_message",
        lambda conv_id, role, content, tool_trace=None, update_title=None: saved.append((role, content)) or {"id": len(saved), "role": role, "content": content},
    )

    class FakeResp:
        ok = True
        status_code = 200
        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [
                            {"text": "Internal hidden chain of thought", "thought": True},
                            {"text": "Visible final answer."},
                        ]
                    }
                }]
            }

    captured = {}
    def fake_post(url, headers=None, json=None, timeout=None, params=None):
        captured["headers"] = headers or {}
        captured["params"] = params
        return FakeResp()

    monkeypatch.setattr(ai_agent.requests, "post", fake_post)
    res = ai_agent.run_ai_analyst_turn("Hi", conversation_id=9)
    assert "Internal hidden chain" not in res["reply"]
    assert res["reply"] == "Visible final answer."
    assert captured["headers"].get("x-goog-api-key") == "secret-gemini-key"
    assert captured["params"] is None


def test_trace_truncation_keeps_valid_json():
    import json
    from db_ai_agent import _safe_trace_json
    huge = [{"tool": "search_orders", "args": {"q": "x" * 500}, "ok": True} for _ in range(50)]
    encoded = _safe_trace_json(huge, max_bytes=16000)
    assert len(encoded) <= 16000
    parsed = json.loads(encoded)
    assert isinstance(parsed, list)
    assert len(parsed) > 0
