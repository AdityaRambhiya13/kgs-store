"""Zero-DB unit tests for backend analytics aggregation and order state rules."""
import os
import sys
from datetime import datetime, timedelta, timezone

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

# Ensure import works without needing live Postgres credentials
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from database import compute_analytics_summary, get_analytics_summary
import database as db_mod


def test_get_analytics_summary_calls_get_all_products_without_kwargs(monkeypatch):
    monkeypatch.setattr(db_mod, "get_all_orders", lambda: [])
    monkeypatch.setattr(db_mod, "get_all_products", lambda: [{"id": 1, "in_stock": True, "is_visible": True}])
    res = get_analytics_summary(days=30)
    assert res["catalog"]["total_products"] == 1
    assert res["valid_orders"] == 0


def test_pincode_serviceability_and_payment_ref_model():
    import re
    from models import PaymentRefUpdate, OrderCreate, CartItem
    import pytest

    allowed = {"421202", "421201", "421203"}
    assert bool(re.fullmatch(r"\d{6}", "421202") and "421202" in allowed)
    assert not bool(re.fullmatch(r"\d{6}", "400001") and "400001" in allowed)

    ref = PaymentRefUpdate(payment_ref="123456789012")
    assert ref.payment_ref == "123456789012"
    with pytest.raises(Exception):
        PaymentRefUpdate(payment_ref="bad!")

    oc = OrderCreate(
        items=[CartItem(product_id=1, name="Atta", price=100, quantity=1)],
        total=100,
        delivery_type="delivery",
        delivery_slot="17:30-21:00",
        substitution_pref="refund",
    )
    assert oc.substitution_pref == "refund"
    assert oc.delivery_slot == "17:30-21:00"


def test_shopping_list_models_and_public_product_hides_cost_price():
    from models import ShoppingListCreate, ShoppingListItemIn, ProductOut

    sl = ShoppingListCreate(
        name="Monthly Ration",
        items=[ShoppingListItemIn(product_id=10, quantity=2)],
    )
    assert sl.name == "Monthly Ration"
    assert sl.items[0].quantity == 2
    assert "cost_price" not in ProductOut.model_fields


def test_order_gstin_and_delivery_note_validation():
    import pytest
    from models import OrderCreate, CartItem, MatchListRequest

    oc = OrderCreate(
        items=[CartItem(product_id=1, name="Atta", price=100, quantity=1)],
        total=100,
        delivery_note="Leave at security gate",
        customer_gstin="27aaapf9753f2zp",
    )
    assert oc.customer_gstin == "27AAAPF9753F2ZP"
    assert oc.delivery_note == "Leave at security gate"

    with pytest.raises(Exception):
        OrderCreate(
            items=[CartItem(product_id=1, name="Atta", price=100, quantity=1)],
            total=100,
            customer_gstin="BAD-GSTIN",
        )

    req = MatchListRequest(text="2 amul butter 100g")
    assert req.text == "2 amul butter 100g"


def test_analytics_excludes_cancelled_and_unverified_upi():
    ist = timezone(timedelta(hours=5, minutes=30))
    today = datetime.now(ist).strftime("%Y-%m-%d 10:00:00")
    orders = [
        {"token": "KGS-1", "phone": "9999999991", "status": "Delivered", "payment_method": "cod", "payment_status": "paid", "total": 500.0, "timestamp": today, "items_json": '[{"name":"Atta 5kg","price":250,"quantity":2,"subtotal":500}]'},
        {"token": "KGS-2", "phone": "9999999991", "status": "Ready for Pickup", "payment_method": "upi", "payment_status": "paid", "total": 300.0, "timestamp": today, "items_json": '[{"name":"Ghee 500ml","price":300,"quantity":1,"subtotal":300}]'},
        {"token": "KGS-3", "phone": "9999999992", "status": "Cancelled", "payment_method": "cod", "payment_status": "pending", "total": 999.0, "timestamp": today, "items_json": "[]"},
        {"token": "KGS-4", "phone": "9999999993", "status": "Processing", "payment_method": "upi", "payment_status": "pending", "total": 450.0, "timestamp": today, "items_json": "[]"},
        {"token": "KGS-5", "phone": "9999999994", "status": "Processing", "payment_method": "upi", "payment_status": "rejected", "total": 700.0, "timestamp": today, "items_json": "[]"},
    ]
    products = [
        {"id": 1, "in_stock": True, "is_visible": True},
        {"id": 2, "in_stock": False, "is_visible": True},
        {"id": 3, "in_stock": True, "is_visible": False},
    ]

    summary = compute_analytics_summary(orders, products, days=30)
    assert summary["total_orders"] == 5
    assert summary["valid_orders"] == 2
    assert summary["cancelled_orders"] == 1
    assert summary["pending_upi_orders"] == 1
    assert summary["rejected_upi_orders"] == 1
    assert summary["total_revenue"] == 800.0
    assert summary["today_revenue"] == 800.0
    assert summary["aov"] == 400.0
    assert summary["payment_split"]["cod"]["revenue"] == 500.0
    assert summary["payment_split"]["upi"]["revenue"] == 300.0
    assert summary["customers"]["unique"] == 1
    assert summary["customers"]["repeat"] == 1
    assert summary["catalog"]["out_of_stock"] == 1
    assert summary["catalog"]["hidden"] == 1
    assert summary["top_skus"][0]["name"] == "Atta 5kg"


def test_no_fastapi_route_shadowing_in_main():
    """Ensure static routes like /api/orders/buy-again are registered before /api/orders/{token}."""
    import ast

    main_path = os.path.join(APP_DIR, "main.py")
    with open(main_path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=main_path)

    http_methods = {"get", "post", "put", "patch", "delete"}
    routes = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and isinstance(dec.func.value, ast.Name)
                    and dec.func.value.id == "app"
                    and dec.func.attr in http_methods
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                    and isinstance(dec.args[0].value, str)
                ):
                    routes.append((node.lineno, dec.func.attr.upper(), dec.args[0].value, node.name))

    routes.sort(key=lambda r: r[0])

    # Confirm key endpoints exist
    paths = {(m, p) for _, m, p, _ in routes}
    assert ("GET", "/api/orders/buy-again") in paths
    assert ("GET", "/api/lists") in paths
    assert ("POST", "/api/catalog/match-list") in paths
    assert ("GET", "/api/store-config") in paths

    # Confirm no dynamic route shadows a later static route with the same method
    conflicts = []
    for i, (ln1, m1, p1, n1) in enumerate(routes):
        if "{" not in p1 or p1 == "/{full_path:path}":
            continue
        parts1 = p1.split("/")
        for ln2, m2, p2, n2 in routes[i + 1 :]:
            if m1 != m2 or p2 == "/{full_path:path}":
                continue
            parts2 = p2.split("/")
            if len(parts1) == len(parts2) and all(a == b or a.startswith("{") for a, b in zip(parts1, parts2)):
                conflicts.append(f"{m1} {p1} (L{ln1} {n1}) shadows {p2} (L{ln2} {n2})")
    assert not conflicts, "Route shadowing detected: " + "; ".join(conflicts)


def test_security_hardening_invariants():
    """Verify critical security fixes stay intact in source and Pydantic models."""
    import math
    import pytest
    from models import ProductCreate, ProductUpdate, StoreStatusUpdate, ProfileUpdateRequest

    main_src = open(os.path.join(APP_DIR, "main.py"), encoding="utf-8").read()
    assert 'ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")' not in main_src
    assert 'allow_origin_regex=r"https://kgs-store' not in main_src
    assert 'response_model=List[ProductOut]' in main_src
    # All public/customer product endpoints must project via ProductOut
    for route_sig in (
        '@app.get("/api/favorites", response_model=List[ProductOut])',
        '@app.get("/api/recommendations", response_model=List[ProductOut])',
        '@app.get("/api/trending", response_model=List[ProductOut])',
    ):
        assert route_sig in main_src, f"Missing ProductOut projection on {route_sig}"

    # Reject javascript: image URLs and infinite floats
    with pytest.raises(Exception):
        ProductCreate(name="X", price=10, description="d", image_url="javascript:alert(1)", category="c")
    with pytest.raises(Exception):
        ProductUpdate(price=math.inf)
    with pytest.raises(Exception):
        ProductCreate(name="X", price=10, description="d", image_url="https://example.com/a.jpg", category="c", stock_qty=-1)

    # StoreStatusUpdate must enforce length bounds and escape HTML
    st = StoreStatusUpdate(is_shutdown=True, title="<b>Closed</b>", message="Back soon")
    assert "<" not in st.title

    # ProfileUpdateRequest accepts optional current_pin
    pu = ProfileUpdateRequest(name="Aditya", current_pin="1234")
    assert pu.current_pin == "1234"
