"""Zero-DB unit tests for the K (Jarvis) bilingual admin engine."""
import os
import sys

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from jarvis import plan_jarvis_action, detect_language, match_grocery_list

SAMPLE_PRODUCTS = [
    {"id": 1, "name": "Amul Butter 100g", "base_name": "Amul Butter", "unit": "100g", "price": 58.0, "mrp": 60.0, "category": "Dairy & Bread", "sub_category": "Butter & Cheese", "in_stock": True, "is_visible": True, "is_newly_launched": False},
    {"id": 2, "name": "Amul Butter 500g", "base_name": "Amul Butter", "unit": "500g", "price": 275.0, "mrp": 285.0, "category": "Dairy & Bread", "sub_category": "Butter & Cheese", "in_stock": True, "is_visible": True, "is_newly_launched": False},
    {"id": 3, "name": "Amul Masti Buttermilk 200ml", "base_name": "Amul Masti Buttermilk", "unit": "200ml", "price": 15.0, "mrp": 15.0, "category": "Dairy & Bread", "sub_category": "Buttermilk & Lassi", "in_stock": True, "is_visible": True, "is_newly_launched": False},
    {"id": 4, "name": "Cadbury Dairy Milk 50g", "base_name": "Cadbury Dairy Milk", "unit": "50g", "price": 45.0, "mrp": 50.0, "category": "Sweet Tooth", "sub_category": "Chocolates", "in_stock": True, "is_visible": True, "is_newly_launched": False},
    {"id": 5, "name": "Parle-G Gold 100g", "base_name": "Parle-G Gold", "unit": "100g", "price": 10.0, "mrp": 10.0, "category": "Snacks & Munchies", "sub_category": "Biscuits", "in_stock": True, "is_visible": True, "is_newly_launched": False},
]


def test_detect_language():
    assert detect_language("increase amul butter price by 10") == "en"
    assert detect_language("amul butter ka bhav 10 rupaye badha do") == "hinglish"
    assert detect_language("अमूल बटर का भाव 10 रुपये बढ़ाओ") == "hi"


def test_strict_whole_word_matching_no_buttermilk_leak():
    res = plan_jarvis_action("list all amul butter", SAMPLE_PRODUCTS)
    ids = set(res.get("context_product_ids", []))
    assert 1 in ids and 2 in ids
    assert 3 not in ids, "Amul Butter query must not match Amul Buttermilk"


def test_context_memory_follow_up_price_increase():
    first = plan_jarvis_action("list all amul butter", SAMPLE_PRODUCTS)
    ctx_ids = first.get("context_product_ids", [])
    assert set(ctx_ids) == {1, 2}

    second = plan_jarvis_action(
        "increase the price of those products by 10 rupees",
        SAMPLE_PRODUCTS,
        context_product_ids=ctx_ids,
        context_label="amul butter",
    )
    assert second["status"] in ("auto_apply", "ready_to_apply", "needs_confirm")
    changed_ids = {c["product_id"] for c in second["changes"]}
    assert changed_ids == {1, 2}
    for ch in second["changes"]:
        assert ch["after"]["price"] == ch["before"]["price"] + 10


def test_navigate_to_displayer_tab():
    res = plan_jarvis_action("take me to the displayer tab", SAMPLE_PRODUCTS)
    assert res["status"] == "navigate"
    assert res.get("navigate_tab") == "visibility"


def test_strict_chocolates_subcategory_lookup():
    res = plan_jarvis_action("lookup for only the chocolates category", SAMPLE_PRODUCTS)
    assert res["status"] == "lookup"
    ids = set(res.get("context_product_ids", []))
    assert ids == {4}


def test_price_decrease_never_negative():
    res = plan_jarvis_action("decrease parle-g price by 100 rupees", SAMPLE_PRODUCTS)
    for ch in res.get("changes", []):
        assert ch["after"]["price"] >= 1


def test_match_grocery_list_deterministic():
    text = """
    1. 2 amul butter 100g
    - 500g amul butter
    parle-g x3
    unicorn magic dust
    """
    rows = match_grocery_list(text, SAMPLE_PRODUCTS)
    assert len(rows) == 4
    assert rows[0]["quantity"] == 2
    assert rows[0]["best_match"]["id"] == 1
    assert rows[1]["quantity"] == 1  # 500g must NOT be treated as count!
    assert rows[1]["best_match"]["id"] == 2
    assert rows[2]["quantity"] == 3
    assert rows[2]["best_match"]["id"] == 5
    assert rows[3]["status"] == "not_found"
