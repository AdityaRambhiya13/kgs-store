# -*- coding: utf-8 -*-
# -*- coding: utf-8 -*-
# 

# main.py — FastAPI Backend

# 

import os

import re

import json

import time

from typing import List, Optional

from contextlib import asynccontextmanager

from datetime import datetime, timedelta, timezone

import hashlib



import bcrypt

import jwt

import uvicorn

import requests

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request, Depends

from fastapi.responses import JSONResponse, FileResponse, Response
import csv
import io

from fastapi.staticfiles import StaticFiles

from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import logging

from pydantic import BaseModel

from dotenv import load_dotenv



import firebase_admin

from firebase_admin import credentials, auth as firebase_auth



import os

from dotenv import load_dotenv



# MUST be loaded before local imports

env_path = os.path.join(os.path.dirname(__file__), ".env")

load_dotenv(env_path)



from database import (
    init_db, close_pool, get_all_products, create_order,
    get_all_orders, get_order_by_token, update_order_status, mark_delivered,
    get_orders_by_phone, get_customer, create_or_update_customer, get_all_customers,
    get_customer_by_email, update_customer_cancels,
    add_product, update_product, delete_product, bulk_reorder_products,
    get_favorites, add_favorite, remove_favorite,
    get_trending_products, get_personalized_recommendations,
    confirm_payment_and_generate_otp, reject_order_payment,
    get_frequently_bought_together, get_smart_reorder_reminders,
    get_similar_products, get_official_categories, make_category_official,
    rename_category, get_store_status, update_store_status,
    apply_jarvis_batch, undo_jarvis_log, get_jarvis_logs,
    log_admin_audit, get_admin_audit_logs, get_analytics_summary,
    update_order_payment_ref, restore_order_stock, increment_otp_attempts,
    get_shopping_lists, create_shopping_list, update_shopping_list, delete_shopping_list
)
from jarvis import plan_jarvis_action, detect_language, match_grocery_list

from models import (

    OrderCreate, OrderOut, OrderStatusUpdate, ProductOut, ProductCreate, ProductUpdate,

    OTPRequest, OTPVerifyRequest, CustomerOut, SignupRequest, LoginRequest, ForgotPinQuestionRequest, ForgotPinVerifyRequest, ResetPinRequest,
    CategoryMakeOfficial, CategoryRename, ChangePinRequest, ProfileUpdateRequest, AdminResetPinRequest, StoreStatusOut, StoreStatusUpdate,
    JarvisCommandRequest, JarvisApplyRequest, JarvisUndoRequest, PaymentRefUpdate,
    ShoppingListCreate, ShoppingListUpdate, MatchListRequest

)

from websocket import manager
from routes.auth_v2 import build_auth_v2_router
from routes.whatsapp_webhook import build_whatsapp_router
from routes.ai_agent import build_ai_agent_router
from services.whatsapp import (
    dispatch_whatsapp_bg,
    notify_admin_new_order,
    notify_admin_payment_ref,
    notify_customer_order_event,
)



# Initialize Firebase Admin

try:

    service_account_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")

    if service_account_json:

        if service_account_json.strip().startswith("{"):

            print("Initializing Firebase Admin from environment variable...")

            cred_dict = json.loads(service_account_json)

            cred = credentials.Certificate(cred_dict)

        else:

            print(f"Initializing Firebase Admin from path: {service_account_json}")

            cred = credentials.Certificate(service_account_json)

    else:

        # Try local path first, then app/ path

        cert_path = "firebase-adminsdk.json"

        if not os.path.exists(cert_path):

            cert_path = os.path.join("app", "firebase-adminsdk.json")

            

        if os.path.exists(cert_path):

            print(f"Initializing Firebase Admin from file: {cert_path}")

            cred = credentials.Certificate(cert_path)

        else:

            print("Firebase Admin config not found (checked firebase-adminsdk.json and app/firebase-adminsdk.json)")

            raise FileNotFoundError("firebase-adminsdk.json not found")

    

    firebase_admin.initialize_app(cred)

except Exception as e:

    print(f"Firebase Admin initialization failed: {e}")



import hmac
import secrets
from core.config import (
    is_production,
    get_allowed_origins,
    is_allowed_origin as _is_allowed_origin,
    get_store_config as _get_store_config,
)
from core.logging_config import configure_logging, init_sentry_if_configured
from core.shared_state import create_state_store

configure_logging()
init_sentry_if_configured()

IS_PROD = is_production()
ALLOWED_ORIGINS = get_allowed_origins(IS_PROD)
state_store = create_state_store()

# Never fall back to a hardcoded weak admin password or silently accept an unset secret key.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or ""
SECRET_KEY = os.getenv("SECRET_KEY") or ""
if not ADMIN_PASSWORD:
    logging.critical("SECURITY: ADMIN_PASSWORD environment variable is NOT set. Admin login is disabled (fail-closed).")
if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)
    logging.critical("SECURITY: SECRET_KEY environment variable is NOT set. Using ephemeral key — set SECRET_KEY for multi-worker/persistent sessions!")


def is_allowed_origin(origin: str) -> bool:
    return _is_allowed_origin(origin, ALLOWED_ORIGINS, IS_PROD)



rate_limit_store: dict = {}

RATE_LIMIT  = int(os.getenv("RATE_LIMIT", "60"))

RATE_WINDOW = 60



# Supabase Config for Image Storage

SUPABASE_URL = "https://iezqlltomqrdkgogdgqu.supabase.co"

SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

BUCKET_NAME = "products"



import asyncio

async def cleanup_rate_limits():
    while True:
        await asyncio.sleep(600)
        state_store.prune()

def check_rate_limit(request: Request, limit: int, window: int, scope: str):
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()
    else:
        client_ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "127.0.0.1")

    key = f"rate_limit:{scope}:{client_ip}"
    if not state_store.check_and_record(key, limit=limit, window_seconds=window):
        raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")



def verify_admin_password(password: str) -> bool:
    if not ADMIN_PASSWORD or not password:
        return False
    return hmac.compare_digest(password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))



security = HTTPBearer()

ALGORITHM = "HS256"



def create_access_token(data: dict, expires_delta: timedelta):

    to_encode = data.copy()

    expire = datetime.now(timezone.utc) + expires_delta

    to_encode.update({"exp": int(expire.timestamp())})

    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)



def get_current_admin(credentials: HTTPAuthorizationCredentials = Depends(security)):

    try:

        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])

        if payload.get("role") != "admin":

            raise HTTPException(status_code=403, detail="Not an admin")

        return payload

    except jwt.ExpiredSignatureError:

        raise HTTPException(status_code=401, detail="Token expired")

    except Exception:

        raise HTTPException(status_code=401, detail="Invalid token")



def hash_pin(pin: str) -> str:

    return bcrypt.hashpw(pin.encode(), bcrypt.gensalt()).decode()


def verify_pin(pin: str, hashed_pin: str) -> bool:
    if not pin or not hashed_pin:
        return False
    try:
        return bcrypt.checkpw(pin.encode(), hashed_pin.encode())
    except ValueError:
        # Constant-time fallback for legacy SHA-256 hashes during migration
        digest = hashlib.sha256(pin.encode()).hexdigest()
        return hmac.compare_digest(digest, str(hashed_pin))


def _is_legacy_sha256(hashed_pin: str) -> bool:
    return bool(hashed_pin) and not str(hashed_pin).startswith("$2")



def _parse_ts_ist_safe(raw: str) -> Optional[datetime]:
    """Parse naive or timezone-aware ISO timestamps into IST-aware datetime."""
    ist = timezone(timedelta(hours=5, minutes=30))
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt.replace(tzinfo=ist) if dt.tzinfo is None else dt.astimezone(ist)
    except Exception:
        return None


def decode_customer_jwt(raw_token: str) -> dict:
    """Decode and validate a customer JWT without requiring the pre-promotion row to still exist."""
    try:
        payload = jwt.decode(raw_token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("role") != "customer" or not payload.get("phone"):
            raise HTTPException(status_code=401, detail="Invalid token")
        return payload
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")


def get_current_customer(credentials: HTTPAuthorizationCredentials = Depends(security)):

    try:

        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])

        if payload.get("role") != "customer":

            raise HTTPException(status_code=403, detail="Not a customer")

        phone = payload.get("phone")
        if not phone:
            raise HTTPException(status_code=401, detail="Invalid token")
        cust = get_customer(phone)
        if not cust or int(cust.get("token_version") or 0) != int(payload.get("tv", -1)):
            raise HTTPException(status_code=401, detail="Session expired. Please log in again.")

        return payload

    except HTTPException:
        raise

    except jwt.ExpiredSignatureError:

        raise HTTPException(status_code=401, detail="Token expired")

    except Exception:

        raise HTTPException(status_code=401, detail="Invalid token")



def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):

    try:

        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])

        role = payload.get("role")
        if role not in ("customer", "admin"):

            raise HTTPException(status_code=403, detail="Unauthorized role")

        if role == "customer":
            phone = payload.get("phone")
            cust = get_customer(phone) if phone else None
            if not cust or int(cust.get("token_version") or 0) != int(payload.get("tv", -1)):
                raise HTTPException(status_code=401, detail="Session expired. Please log in again.")

        return payload

    except HTTPException:
        raise

    except jwt.ExpiredSignatureError:

        raise HTTPException(status_code=401, detail="Token expired")

    except Exception:

        raise HTTPException(status_code=401, detail="Invalid token")



@asynccontextmanager

async def lifespan(app: FastAPI):

    init_db()

    cleanup_task = asyncio.create_task(cleanup_rate_limits())

    print("=" * 55)

    print("KGS Grain Store - FastAPI Backend v3.0")

    print("=" * 55)

    yield

    cleanup_task.cancel()
    close_pool()



app = FastAPI(
    title="KGS Grain Store API",
    version="3.0.0",
    lifespan=lifespan,
    docs_url=None if IS_PROD else "/docs",
    redoc_url=None if IS_PROD else "/redoc",
    openapi_url=None if IS_PROD else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+" if not IS_PROD else None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Requested-With"],
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

# Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), payment=(), usb=()"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://*.googleapis.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "img-src 'self' data: https://*.supabase.co https://*.googleusercontent.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self' https://*.supabase.co https://*.googleapis.com wss://*; "
        "frame-ancestors 'none'; base-uri 'self'; object-src 'none';"
    )
    if request.url.path.startswith(("/api/auth/", "/api/orders", "/api/admin/")):
        response.headers["Cache-Control"] = "no-store"
    return response



from fastapi.exceptions import RequestValidationError

from fastapi.responses import JSONResponse



@app.exception_handler(RequestValidationError)

async def validation_exception_handler(request: Request, exc: RequestValidationError):

    return JSONResponse(status_code=422, content={"detail": exc.errors()})



@app.exception_handler(Exception)

async def global_exception_handler(request: Request, exc: Exception):
    logging.exception(f"Unhandled exception on {request.method} {request.url.path}: {exc}")
    headers = {}
    origin = request.headers.get("origin") or ""
    if is_allowed_origin(origin):
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Vary"] = "Origin"
    return JSONResponse(status_code=500, content={"detail": "Internal server error"}, headers=headers)



from fastapi.exceptions import HTTPException

from starlette.exceptions import HTTPException as StarletteHTTPException



@app.exception_handler(StarletteHTTPException)

async def starlette_http_exception_handler(request, exc):

    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})



@app.exception_handler(HTTPException)

async def http_exception_handler(request: Request, exc: HTTPException):

    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})



# In-memory caching for products
_products_cache = {
    "all_products": None,
    "timestamp": 0.0
}
PRODUCTS_CACHE_TTL = 300  # 5 minutes cache TTL

def get_cached_products():
    # Single source of truth in database.py (eliminates dual-cache desync)
    return get_all_products()

def invalidate_products_cache():
    from database import _invalidate_products_cache as _db_invalidate
    _db_invalidate()

@app.get("/api/products", response_model=List[ProductOut])
def list_products(request: Request):
    check_rate_limit(request, limit=120, window=60, scope="products")
    # Public catalog endpoint NEVER exposes hidden products
    products = [p for p in get_cached_products() if p.get("is_visible", True)]
    return products

@app.get("/api/admin/products", response_model=List[ProductOut])
def admin_list_products(request: Request, admin: dict = Depends(get_current_admin)):
    check_rate_limit(request, limit=120, window=60, scope="admin-products")
    return get_cached_products()



def is_pincode_serviceable(pincode: str, allowed: List[str]) -> bool:
    pin = (pincode or "").strip()
    return bool(re.fullmatch(r"\d{6}", pin) and pin in set(allowed))


@app.get("/api/store-config")
def api_get_store_config():
    """Public store serviceability & delivery slot configuration."""
    return _get_store_config()


@app.post("/api/orders")

async def place_order(order: OrderCreate, request: Request, customer_token: dict = Depends(get_current_customer)):

    store_status = get_store_status()
    if store_status.get("is_shutdown"):
        raise HTTPException(status_code=503, detail="Store is temporarily closed for updates. Please check back soon!")

    check_rate_limit(request, limit=10, window=600, scope="orders")

    

    phone = customer_token.get("phone")

    db_cust = await asyncio.to_thread(get_customer, phone)

    if not db_cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    if os.getenv("REQUIRE_VERIFIED_PHONE", "false").lower() == "true":
        if str(phone).startswith("email_") or not db_cust.get("phone_verified"):
            raise HTTPException(
                status_code=403,
                detail="Please verify your real WhatsApp/mobile number before placing an order.",
            )

        

    try:

        cancels = json.loads(db_cust.get("cancel_timestamps", "[]"))

    except Exception:
        cancels = []

        

    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    one_hour_ago = now - timedelta(hours=1)
    recent_cancels = [
        c for c in cancels
        if (parsed := _parse_ts_ist_safe(c)) is not None and parsed > one_hour_ago
    ]

    

    if len(recent_cancels) >= 3:

        raise HTTPException(status_code=403, detail="Too many cancellations. You are blocked from placing new orders for 1 hour.")

        

    if len(recent_cancels) != len(cancels):

        await asyncio.to_thread(update_customer_cancels, phone, json.dumps(recent_cancels))



    all_prods = await asyncio.to_thread(get_all_products)
    products = {p["id"]: p for p in all_prods}

    validated_items = []

    calculated_total = 0.0



    # Deduplicate/aggregate duplicate product_ids so quantity cap cannot be bypassed
    merged_qty: dict = {}
    for item in order.items:
        merged_qty[item.product_id] = merged_qty.get(item.product_id, 0) + item.quantity
    if len(merged_qty) > 100:
        raise HTTPException(status_code=400, detail="Too many distinct items in one order (max 100)")

    for pid, qty in merged_qty.items():

        if qty > 100:

            raise HTTPException(status_code=400, detail="Maximum quantity per item is 100.")

        if pid not in products:

            raise HTTPException(status_code=400, detail="Product not found")

        product = products[pid]

        if not product.get("is_visible", True):

            raise HTTPException(status_code=400, detail=f"Product '{product['name']}' is no longer available.")

        if not product.get("in_stock", True):

            raise HTTPException(status_code=400, detail=f"Product '{product['name']}' is out of stock.")

        subtotal = round(float(product["price"]) * qty, 2)

        calculated_total = round(calculated_total + subtotal, 2)

        validated_items.append({

            "product_id": pid,

            "name": product["name"],

            "price": product["price"],

            "quantity": qty,

            "subtotal": subtotal,

        })



    cfg = _get_store_config()
    if order.delivery_type == "delivery" and calculated_total < cfg["free_delivery_threshold"]:
        calculated_total += cfg["delivery_fee"]



    if abs(calculated_total - order.total) > 1.0:

        raise HTTPException(status_code=400, detail="Total mismatch")



    address_str = db_cust.get("address")

    if order.delivery_type == "delivery" and order.address:

        address_dict = order.address.model_dump()
        if not is_pincode_serviceable(address_dict.get("pincode", ""), cfg["serviceable_pincodes"]):
            allowed_str = ", ".join(cfg["serviceable_pincodes"])
            raise HTTPException(
                status_code=400,
                detail=f"Sorry, we currently deliver only to PIN codes: {allowed_str}. You can choose free Store Pickup or contact us on WhatsApp."
            )

        address_str = json.dumps(address_dict)

        if order.save_as_home:

            await asyncio.to_thread(create_or_update_customer, phone=phone, address=address_str)



    if order.delivery_type == "delivery" and not address_str:
        raise HTTPException(status_code=400, detail="Delivery address is required for home delivery orders.")

    if order.delivery_type == "delivery" and address_str:
        try:
            saved_addr = json.loads(address_str)
            saved_pin = str(saved_addr.get("pincode") or "").strip() if isinstance(saved_addr, dict) else ""
        except Exception:
            saved_pin = ""
        if not saved_pin or not is_pincode_serviceable(saved_pin, cfg["serviceable_pincodes"]):
            allowed_str = ", ".join(cfg["serviceable_pincodes"])
            raise HTTPException(
                status_code=400,
                detail=f"Sorry, we currently deliver only to PIN codes: {allowed_str}. You can choose free Store Pickup or contact us on WhatsApp."
            )

    safe_slot = order.delivery_slot.strip() if order.delivery_slot else None
    if safe_slot and safe_slot not in cfg["delivery_slots"]:
        raise HTTPException(status_code=400, detail="Invalid delivery slot selected.")

    idempotency_key = request.headers.get("idempotency-key")
    try:
        token, delivery_otp = await asyncio.to_thread(
            create_order,
            phone,
            validated_items,
            calculated_total,
            order.delivery_type,
            order.delivery_time,
            address_str,
            order.payment_method,
            order.substitution_pref,
            safe_slot,
            order.delivery_note,
            order.customer_gstin,
            idempotency_key,
        )
    except ValueError as stock_err:
        raise HTTPException(status_code=409, detail=str(stock_err))

    response = {
        "token": token,
        "total": calculated_total,
        "status": "Processing",
        "payment_method": order.payment_method,
        "substitution_pref": order.substitution_pref,
        "delivery_slot": safe_slot,
    }

    if delivery_otp:

        response["delivery_otp"] = delivery_otp



    # Broadcast new order PII ONLY to authenticated admin channel (never to public customers!)
    try:
        await manager.broadcast("admin", {
            "type": "new_order",
            "token": token,
            "customer_name": db_cust.get("name") or "Anonymous User",
            "phone": phone
        })
    except Exception as ws_err:
        logging.error(f"WebSocket broadcast error: {ws_err}")

    # Non-blocking WhatsApp alerts (safe no-op if MBG Card / Meta API is unconfigured)
    is_verified_phone = bool(db_cust.get("phone_verified")) and not str(phone).startswith("email_")
    dispatch_whatsapp_bg(
        notify_admin_new_order,
        token,
        db_cust.get("name") or "Customer",
        phone,
        validated_items,
        calculated_total,
        order.payment_method,
        order.delivery_type,
        safe_slot,
        is_verified_phone,
    )
    if not str(phone).startswith("email_"):
        dispatch_whatsapp_bg(
            notify_customer_order_event,
            phone,
            token,
            "placed",
            calculated_total,
            order.delivery_type,
            delivery_otp,
        )

    return response


@app.patch("/api/orders/{order_token}/payment-ref")
async def submit_payment_ref(order_token: str, body: PaymentRefUpdate, request: Request, customer_token: dict = Depends(get_current_customer)):
    """Customer submits optional UPI UTR/reference number for faster manual verification."""
    check_rate_limit(request, limit=15, window=60, scope="payment-ref")
    order = await asyncio.to_thread(get_order_by_token, order_token)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("phone") != customer_token.get("phone"):
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("payment_method") != "upi":
        raise HTTPException(status_code=400, detail="Payment reference is only applicable for UPI orders")
    if order.get("payment_status") in ("paid", "rejected"):
        raise HTTPException(status_code=400, detail="Payment reference can no longer be updated for this order")
    if order.get("status") in ("Cancelled", "Delivered"):
        raise HTTPException(status_code=400, detail=f"Cannot update payment reference on a {order.get('status')} order")
    ref_status = await asyncio.to_thread(update_order_payment_ref, order_token, body.payment_ref)
    if ref_status == "duplicate":
        raise HTTPException(status_code=409, detail="This UPI reference number has already been used on another order")
    if ref_status == "locked":
        raise HTTPException(status_code=400, detail="Payment reference can no longer be updated for this order")
    if ref_status != "ok":
        raise HTTPException(status_code=500, detail="Failed to save payment reference")
    clean_ref = body.payment_ref.strip().upper()
    await manager.broadcast("admin", {"type": "payment_ref_submitted", "token": order_token, "payment_ref": clean_ref})
    dispatch_whatsapp_bg(notify_admin_payment_ref, order_token, clean_ref, str(order.get("phone") or ""))
    return {"message": "UPI reference saved. Store will verify shortly.", "payment_ref": clean_ref}


@app.post("/api/admin/orders/{order_token}/confirm-payment")
async def confirm_payment(order_token: str, request: Request, admin_token: dict = Depends(get_current_admin)):
    """Admin confirms payment received. Generates delivery OTP and moves order to Ready for Pickup."""
    check_rate_limit(request, limit=30, window=60, scope="admin-confirm-payment")
    order = await asyncio.to_thread(get_order_by_token, order_token)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("payment_status") == "paid":
        raise HTTPException(status_code=400, detail="Payment already confirmed for this order")
    if order.get("status") in ("Cancelled", "Delivered"):
        raise HTTPException(status_code=400, detail=f"Cannot confirm payment on a {order.get('status')} order")
    ok, plain_otp = await asyncio.to_thread(confirm_payment_and_generate_otp, order_token)
    if not ok:
        raise HTTPException(status_code=409, detail="Order could not be confirmed (status or payment method changed).")
    logging.info(f"ADMIN_ACTION: Payment confirmed for order {order_token} by admin")
    await asyncio.to_thread(log_admin_audit, "confirm_payment", "order", order_token, {"total": order.get("total")})
    ws_msg = {"type": "status_update", "token": order_token, "status": "Ready for Pickup"}
    await manager.broadcast("admin", ws_msg)
    await manager.send_to_customer(order.get("phone"), ws_msg)
    dispatch_whatsapp_bg(
        notify_customer_order_event,
        str(order.get("phone") or ""),
        order_token,
        "ready",
        float(order.get("total") or 0),
        str(order.get("delivery_type") or "pickup"),
        plain_otp,
    )
    return {"message": "Payment confirmed. Order moved to Ready for Pickup.", "otp_generated": plain_otp is not None}



@app.post("/api/admin/orders/{order_token}/reject-payment")
async def reject_payment(order_token: str, request: Request, admin: dict = Depends(get_current_admin)):
    check_rate_limit(request, limit=30, window=60, scope="admin-payment")
    order = await asyncio.to_thread(get_order_by_token, order_token)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    if order.get("payment_method") != "upi":
        raise HTTPException(status_code=400, detail="Only UPI orders can be payment-rejected")
    if order.get("payment_status") == "paid":
        raise HTTPException(status_code=400, detail="Cannot reject an already-paid order")
    if order.get("status") in ("Cancelled", "Delivered"):
        raise HTTPException(status_code=400, detail=f"Cannot reject payment on a {order.get('status')} order")
    updated = await asyncio.to_thread(reject_order_payment, order_token)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update payment status")
    
    logging.warning(f"ADMIN_ACTION: Payment REJECTED for order {order_token} by admin")
    await asyncio.to_thread(log_admin_audit, "reject_payment", "order", order_token, {"total": order.get("total")})
    ws_msg = {"type": "payment_rejected", "token": order_token}
    await manager.broadcast("admin", ws_msg)
    await manager.send_to_customer(order.get("phone"), ws_msg)
    dispatch_whatsapp_bg(
        notify_customer_order_event,
        str(order.get("phone") or ""),
        order_token,
        "payment_rejected",
    )
    return {"message": "Payment marked as rejected. Customer will be notified."}


@app.get("/api/orders")

def list_all_orders(request: Request, admin_token: dict = Depends(get_current_admin)):

    check_rate_limit(request, limit=60, window=60, scope="admin-orders")

    orders = get_all_orders()
    # Strip delivery OTP — admin must not know it; only customer has it
    for o in orders:
        o.pop("delivery_otp", None)
    return orders



@app.get("/api/admin/customers", response_model=List[CustomerOut])

def list_customers(request: Request, admin: dict = Depends(get_current_admin)):

    check_rate_limit(request, limit=60, window=60, scope="admin-customers")

    return get_all_customers()



@app.post("/api/admin/customers/{phone}/reset-pin")
def admin_reset_customer_pin(phone: str, body: AdminResetPinRequest, request: Request, admin: dict = Depends(get_current_admin)):
    check_rate_limit(request, limit=60, window=60, scope="admin-reset-pin")
    cleaned_phone = phone.replace(" ", "").replace("-", "").replace("+", "")
    if cleaned_phone.startswith("91") and len(cleaned_phone) == 12:
        cleaned_phone = cleaned_phone[2:]
    elif cleaned_phone.startswith("0") and len(cleaned_phone) == 11:
        cleaned_phone = cleaned_phone[1:]
        
    customer = get_customer(cleaned_phone)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
        
    hashed_pin = hash_pin(body.new_pin)
    create_or_update_customer(phone=cleaned_phone, pin_hash=hashed_pin, bump_token_version=True)
    log_admin_audit("admin_reset_pin", "customer", cleaned_phone[-4:].rjust(10, "*"), {})
    return {"message": "Customer PIN reset successfully"}



@app.get("/api/orders/history")

def get_customer_orders(request: Request, customer_token: dict = Depends(get_current_customer)):

    check_rate_limit(request, limit=30, window=60, scope="customer-orders")

    return get_orders_by_phone(customer_token.get("phone"))



@app.get("/api/orders/buy-again")
def api_get_buy_again(limit: int = 12, customer_token: dict = Depends(get_current_customer)):
    """Return customer's most frequently ordered live in-stock SKUs for 1-tap Buy Again."""
    phone = customer_token.get("phone")
    orders = get_orders_by_phone(phone)
    freq = {}
    for o in orders[:30]:
        if o.get("status") == "Cancelled":
            continue
        try:
            items = json.loads(o.get("items_json") or "[]")
        except Exception:
            items = []
        for it in items:
            pid = it.get("product_id") or it.get("id")
            if pid:
                freq[int(pid)] = freq.get(int(pid), 0) + max(1, int(it.get("quantity") or 1))
    if not freq:
        return {"items": []}
    live_map = {p["id"]: p for p in get_cached_products()}
    ranked = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)
    result = []
    for pid, count in ranked:
        prod = live_map.get(pid)
        if prod and prod.get("is_visible", True) is not False and prod.get("in_stock", True) is not False:
            # Never leak wholesale cost_price — project via ProductOut
            safe_item = ProductOut(**prod).model_dump()
            safe_item["times_ordered"] = count
            result.append(safe_item)
        if len(result) >= max(1, min(int(limit or 12), 24)):
            break
    return {"items": result}



@app.get("/api/orders/{token}")

def get_order_details(token: str, request: Request, user: dict = Depends(get_current_user)):

    check_rate_limit(request, limit=60, window=60, scope="order-status")

    order = get_order_by_token(token)

    if not order:

        raise HTTPException(status_code=404, detail="Order not found")

    # If customer, verify ownership. If admin, allow all.

    if user.get("role") == "customer" and order["phone"] != user.get("phone"):

        raise HTTPException(status_code=404, detail="Order not found")

    if user.get("role") == "admin":
        order.pop("delivery_otp", None)

    return order



@app.post("/api/orders/{token}/cancel")

async def cancel_customer_order(token: str, request: Request, customer_token: dict = Depends(get_current_customer)):

    check_rate_limit(request, limit=10, window=60, scope="order-cancel")

    phone = customer_token.get("phone")

    order = await asyncio.to_thread(get_order_by_token, token)

    

    if not order or order["phone"] != phone:

        raise HTTPException(status_code=404, detail="Order not found")

        

    if order["status"] != "Processing":

        raise HTTPException(status_code=400, detail="Only 'Processing' orders can be cancelled")

        

    updated = await asyncio.to_thread(update_order_status, token, "Cancelled", "Processing")

    if not updated:
        raise HTTPException(status_code=409, detail="Order could not be cancelled (status changed).")

    # Restore reserved/decremented stock atomically
    await asyncio.to_thread(restore_order_stock, token)

    db_cust = await asyncio.to_thread(get_customer, phone)

    try:
        cancels = json.loads(db_cust.get("cancel_timestamps", "[]"))
    except Exception:
        cancels = []

    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    cancels.append(now.isoformat())
    one_hour_ago = now - timedelta(hours=1)
    recent_cancels = [
        c for c in cancels
        if (parsed := _parse_ts_ist_safe(c)) is not None and parsed > one_hour_ago
    ]
    await asyncio.to_thread(update_customer_cancels, phone, json.dumps(recent_cancels))

    ws_msg = {"type": "status_update", "token": token, "status": "Cancelled"}
    await manager.broadcast("admin", ws_msg)
    await manager.send_to_customer(phone, ws_msg)
    dispatch_whatsapp_bg(notify_customer_order_event, str(phone or ""), token, "cancelled")

    

    count = len(recent_cancels)

    if count >= 3:

        msg = f"Order cancelled. You have cancelled {count} of 3 times allowed in this hour. You are now blocked for 1 hour."

    else:

        msg = f"Order cancelled. You have cancelled {count} of 3 times allowed in this hour."

        

    return {"token": token, "status": "Cancelled", "message": msg}



@app.patch("/api/orders/{token}/status")

async def update_status(token: str, body: OrderStatusUpdate, request: Request, admin_token: dict = Depends(get_current_admin)):

    check_rate_limit(request, limit=60, window=60, scope="admin-orders-update")

    order = await asyncio.to_thread(get_order_by_token, token)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    ALLOWED_TRANSITIONS = {
        "Processing": {"Ready for Pickup", "Cancelled"},
        "Ready for Pickup": {"Delivered", "Cancelled"},
        "Delivered": set(),
        "Cancelled": set(),
    }
    current_status = order.get("status", "Processing")
    if body.status != current_status and body.status not in ALLOWED_TRANSITIONS.get(current_status, set()):
        raise HTTPException(status_code=400, detail=f"Cannot transition order from '{current_status}' to '{body.status}'.")

    # Never allow unpaid/rejected UPI orders to be fulfilled (pickup OR delivery)
    if body.status in ("Ready for Pickup", "Delivered") and order.get("payment_method") == "upi" and order.get("payment_status") != "paid":
        raise HTTPException(status_code=400, detail="UPI payment must be confirmed before marking this order ready or delivered.")

    if body.status == "Delivered":
        if order["delivery_type"] == "delivery":
            if int(order.get("otp_attempts") or 0) >= 5:
                raise HTTPException(status_code=423, detail="Delivery OTP locked after 5 failed attempts. Verify manually and reset.")
            expected_otp = str(order.get("delivery_otp") or "")
            provided_otp = str(body.otp or "")
            if not expected_otp or not hmac.compare_digest(provided_otp, expected_otp):
                attempts = await asyncio.to_thread(increment_otp_attempts, token)
                remaining = max(0, 5 - attempts)
                raise HTTPException(status_code=400, detail=f"Invalid Delivery OTP ({remaining} attempts remaining)")

        updated = await asyncio.to_thread(mark_delivered, token, current_status)
        logging.info(f"ADMIN_ACTION: Order {token} marked DELIVERED by admin")
    else:
        updated = await asyncio.to_thread(update_order_status, token, body.status, current_status)
        if updated and body.status == "Cancelled":
            await asyncio.to_thread(restore_order_stock, token)
        logging.info(f"ADMIN_ACTION: Order {token} status changed to {body.status} by admin")

    if not updated:
        raise HTTPException(status_code=409, detail="Order status changed concurrently. Please refresh.")

    await asyncio.to_thread(log_admin_audit, "update_order_status", "order", token, {"from": current_status, "to": body.status})
    ws_msg = {"type": "status_update", "token": token, "status": body.status}
    await manager.broadcast("admin", ws_msg)
    await manager.send_to_customer(order.get("phone"), ws_msg)
    wa_event_map = {"Ready for Pickup": "ready", "Delivered": "delivered", "Cancelled": "cancelled"}
    if body.status in wa_event_map:
        dispatch_whatsapp_bg(
            notify_customer_order_event,
            str(order.get("phone") or ""),
            token,
            wa_event_map[body.status],
            float(order.get("total") or 0),
            str(order.get("delivery_type") or "pickup"),
            order.get("delivery_otp"),
        )

    return {"token": token, "status": body.status}



class AdminLoginInfo(BaseModel):

    password: str



@app.post("/api/auth/admin-login")

def admin_login(body: AdminLoginInfo, request: Request):

    check_rate_limit(request, limit=5, window=60, scope="admin-auth")

    if not verify_admin_password(body.password):

        raise HTTPException(status_code=401, detail="Unauthorized")

    token = create_access_token({"role": "admin"}, timedelta(hours=12))

    return {"access_token": token, "role": "admin"}



# ── Admin Product Management ─────────────────────────────



@app.post("/api/admin/products", status_code=201)

def admin_add_product(body: ProductCreate, admin: dict = Depends(get_current_admin)):

    product_id = add_product(
        name=body.name,
        price=body.price,
        mrp=body.mrp,
        description=body.description,
        image_url=body.image_url,
        category=body.category,
        sub_category=body.sub_category or "",
        base_name=body.base_name or "",
        unit=body.unit,
        is_visible=body.is_visible,
        in_stock=body.in_stock,
        is_newly_launched=body.is_newly_launched,
        display_order=body.display_order,
    )

    if product_id is None:
        raise HTTPException(status_code=500, detail="Failed to add product")

    if body.stock_qty is not None or body.low_stock_threshold != 5:
        update_product(product_id, {
            "stock_qty": body.stock_qty,
            "low_stock_threshold": body.low_stock_threshold,
        })

    invalidate_products_cache()
    log_admin_audit("add_product", "product", str(product_id), {"name": body.name, "price": body.price})

    return {"id": product_id, "message": "Product added successfully"}



@app.patch("/api/admin/products/{product_id}")

def admin_update_product(product_id: int, body: ProductUpdate, admin: dict = Depends(get_current_admin)):

    updates = body.model_dump(exclude_unset=True)

    if not updates:

        raise HTTPException(status_code=400, detail="No update data provided")

    success = update_product(product_id, updates)

    if not success:

        raise HTTPException(status_code=404, detail="Product not found or update failed")

    invalidate_products_cache()
    safe_audit = {k: v for k, v in updates.items() if k != "cost_price"}
    log_admin_audit("update_product", "product", str(product_id), safe_audit)

    return {"message": "Product updated successfully"}



@app.delete("/api/admin/products/{product_id}")

def admin_delete_product(product_id: int, admin: dict = Depends(get_current_admin)):

    success = delete_product(product_id)

    if not success:

        raise HTTPException(status_code=404, detail="Product not found or deletion failed")

    invalidate_products_cache()

    return {"message": "Product deleted successfully"}



class BulkReorderRequest(BaseModel):
    product_ids: List[int]
    clear_ids: List[int] = []


@app.post("/api/admin/products/bulk-reorder")
def admin_bulk_reorder(body: BulkReorderRequest, request: Request, admin: dict = Depends(get_current_admin)):
    check_rate_limit(request, limit=60, window=60, scope="admin-bulk-reorder")
    success = bulk_reorder_products(body.product_ids, body.clear_ids or [])
    if not success:
        raise HTTPException(status_code=500, detail="Failed to reorder products")
    invalidate_products_cache()
    return {"message": "Products reordered successfully"}



@app.get("/api/auth/me")

def get_me(request: Request, customer: dict = Depends(get_current_customer)):

    check_rate_limit(request, limit=60, window=60, scope="auth-me")

    # Needed for checkout page to prefill data/address

    db_cust = get_customer(customer.get("phone"))

    if not db_cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    address_data = None

    if db_cust["address"]:

        try:

            address_data = json.loads(db_cust["address"])

        except:

            pass

            

    is_temp_phone = str(db_cust["phone"]).startswith("email_")
    return {
        "phone": "" if is_temp_phone else db_cust["phone"],
        "name": db_cust["name"],
        "email": db_cust.get("email"),
        "email_verified": bool(db_cust.get("email_verified")),
        "phone_verified": bool(db_cust.get("phone_verified")) and not is_temp_phone,
        "whatsapp_opt_in": bool(db_cust.get("whatsapp_opt_in", True)),
        "address": address_data,
        "has_security_question": bool(db_cust.get("security_question")),
    }



@app.patch("/api/auth/profile")
def update_profile(body: ProfileUpdateRequest, request: Request, customer: dict = Depends(get_current_customer)):
    check_rate_limit(request, limit=10, window=60, scope="auth-profile-update")
    name = body.name.strip()
    if not name or len(name) < 2:
        raise HTTPException(status_code=400, detail="Name must be at least 2 characters")
    if len(name) > 60:
        raise HTTPException(status_code=400, detail="Name too long")
    phone = customer.get("phone")

    security_question = body.security_question
    security_answer_hash = None
    if security_question or body.security_answer:
        if not security_question or not body.security_answer:
            raise HTTPException(status_code=400, detail="Both security question and answer must be provided to update security details")
        if not body.current_pin:
            raise HTTPException(status_code=400, detail="Current PIN is required to update security question and answer")
        db_cust = get_customer(phone)
        if not db_cust or not verify_pin(body.current_pin, db_cust.get("pin_hash")):
            raise HTTPException(status_code=401, detail="Incorrect current PIN")
        ans_normalized = body.security_answer.strip().lower()
        security_answer_hash = hash_pin(ans_normalized)

    create_or_update_customer(
        phone=phone,
        name=name,
        security_question=security_question,
        security_answer_hash=security_answer_hash
    )
    return {"message": "Profile updated", "name": name}




@app.get("/api/auth/check-phone")

def check_phone(phone: str, request: Request):

    check_rate_limit(request, limit=60, window=60, scope="auth-check-phone")

    # Optional endpoint to check if phone exists

    cleaned = phone.replace(" ", "").replace("-", "").replace("+", "")

    if cleaned.startswith("91") and len(cleaned) == 12:

        cleaned = cleaned.removeprefix("91")

    

    customer = get_customer(cleaned)

    return {"exists": bool(customer)}



@app.post("/api/auth/signup")
def signup(body: SignupRequest, request: Request):
    check_rate_limit(request, limit=5, window=60, scope="auth-signup")
    
    if get_customer(body.phone):
        raise HTTPException(status_code=400, detail="Phone number is already registered")
        
    pin_hash = hash_pin(body.pin)
    
    # Normalize security answer and hash it
    ans_normalized = body.security_answer.strip().lower()
    security_answer_hash = hash_pin(ans_normalized)
    
    # Save user to database
    create_or_update_customer(
        phone=body.phone,
        name=body.name,
        pin_hash=pin_hash,
        security_question=body.security_question,
        security_answer_hash=security_answer_hash
    )
    
    token = create_access_token({"role": "customer", "phone": body.phone, "tv": 0}, timedelta(days=7))
    return {
        "verified": True,
        "phone": body.phone,
        "name": body.name,
        "access_token": token,
        "message": "Signup successful"
    }



failed_login_attempts = {}

@app.post("/api/auth/login")

def login(body: LoginRequest, request: Request):

    check_rate_limit(request, limit=20, window=60, scope="auth-login")

    

    customer = get_customer(body.identifier)

    if not customer:

        customer = get_customer_by_email(body.identifier)

        

    if not customer:

        raise HTTPException(status_code=401, detail="Invalid phone number/email or PIN")

        
    phone = customer["phone"]
    now = time.time()
    
    # Check if account is locked
    lock_info = failed_login_attempts.get(phone)
    if lock_info and lock_info["locked_until"] > now:
        minutes_left = int((lock_info["locked_until"] - now + 59) // 60)
        raise HTTPException(
            status_code=423,
            detail=f"Account temporarily locked due to too many failed attempts. Try again in {minutes_left} minutes."
        )

    if not verify_pin(body.pin, customer.get("pin_hash")):
        logging.warning(f"FAILED_LOGIN: Attempt on phone {customer['phone'][-4:].rjust(10, '*')}")

        lock_info = failed_login_attempts.get(phone, {"attempts": 0, "locked_until": 0, "last_attempt": 0})
        lock_info["attempts"] += 1
        lock_info["last_attempt"] = now

        if lock_info["attempts"] >= 5:
            lock_info["locked_until"] = now + 900  # 15 minutes lockout
            failed_login_attempts[phone] = lock_info
            raise HTTPException(
                status_code=423,
                detail="Account locked for 15 minutes due to 5 failed PIN attempts."
            )
        else:
            failed_login_attempts[phone] = lock_info
            raise HTTPException(
                status_code=401,
                detail="Invalid phone number/email or PIN"
            )

    # Auto-upgrade legacy unsalted SHA-256 PIN hashes to bcrypt on successful login
    if _is_legacy_sha256(customer.get("pin_hash")):
        try:
            create_or_update_customer(phone=phone, pin_hash=hash_pin(body.pin))
        except Exception:
            logging.warning(f"Could not upgrade legacy PIN hash for {phone[-4:].rjust(10, '*')}")

    # Clear lockout on success
    failed_login_attempts.pop(phone, None)

    token = create_access_token({"role": "customer", "phone": customer["phone"], "tv": int(customer.get("token_version") or 0)}, timedelta(days=7))

    return {

        "verified": True,

        "phone": customer["phone"],

        "name": customer.get("name"),

        "address": customer.get("address"),

        "access_token": token

    }



@app.post("/api/auth/forgot-pin/question")
def forgot_pin_question(body: ForgotPinQuestionRequest, request: Request):
    check_rate_limit(request, limit=5, window=60, scope="forgot-pin-question")
    customer = get_customer(body.phone)
    if not customer:
        raise HTTPException(status_code=404, detail="Phone number not registered")
        
    question = customer.get("security_question")
    if not question:
        raise HTTPException(
            status_code=400, 
            detail="Security question is not configured for this account. Please contact store admin to reset your PIN."
        )
        
    return {"security_question": question}

@app.post("/api/auth/forgot-pin/verify")
def forgot_pin_verify(body: ForgotPinVerifyRequest, request: Request):
    check_rate_limit(request, limit=5, window=60, scope="forgot-pin-verify")
    customer = get_customer(body.phone)
    if not customer:
        raise HTTPException(status_code=401, detail="Invalid phone number or answer")
    phone = customer["phone"]
    now = time.time()
    lock_key = f"sec:{phone}"
    lock_info = failed_login_attempts.get(lock_key)
    if lock_info and lock_info["locked_until"] > now:
        raise HTTPException(status_code=423, detail="Too many failed attempts. Please try again later.")
        
    ans_hash = customer.get("security_answer_hash")
    if not ans_hash:
        raise HTTPException(
            status_code=400, 
            detail="Security question is not configured for this account. Please contact store admin to reset your PIN."
        )
        
    # Verify the answer (normalized to lowercase and stripped)
    if not verify_pin(body.security_answer, ans_hash):
        lock_info = failed_login_attempts.get(lock_key, {"attempts": 0, "locked_until": 0})
        lock_info["attempts"] += 1
        if lock_info["attempts"] >= 5:
            lock_info["locked_until"] = now + 900
        failed_login_attempts[lock_key] = lock_info
        raise HTTPException(status_code=401, detail="Invalid phone number or answer")
        
    failed_login_attempts.pop(lock_key, None)
    reset_token = create_access_token(
        {"role": "reset", "phone": customer["phone"], "tv": int(customer.get("token_version") or 0)},
        timedelta(minutes=15),
    )
    return {
        "verified": True,
        "name": customer.get("name", "User"),
        "token": reset_token
    }

@app.post("/api/auth/change-pin")
def change_pin(body: ChangePinRequest, request: Request, customer_token: dict = Depends(get_current_customer)):
    check_rate_limit(request, limit=5, window=60, scope="change-pin")
    phone = customer_token.get("phone")
    customer = get_customer(phone)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    now = time.time()
    lock_key = f"cpin:{phone}"
    lock_info = failed_login_attempts.get(lock_key)
    if lock_info and lock_info["locked_until"] > now:
        raise HTTPException(status_code=423, detail="Too many failed attempts. Please try again in 15 minutes.")
        
    if not verify_pin(body.old_pin, customer["pin_hash"]):
        lock_info = failed_login_attempts.get(lock_key, {"attempts": 0, "locked_until": 0})
        lock_info["attempts"] += 1
        if lock_info["attempts"] >= 5:
            lock_info["locked_until"] = now + 900
        failed_login_attempts[lock_key] = lock_info
        raise HTTPException(status_code=401, detail="Incorrect current PIN")

    failed_login_attempts.pop(lock_key, None)
    new_pin_hash = hash_pin(body.new_pin)
    create_or_update_customer(phone, pin_hash=new_pin_hash, bump_token_version=True)
    updated_cust = get_customer(phone)
    new_token = create_access_token({"role": "customer", "phone": phone, "tv": int((updated_cust or {}).get("token_version") or 0)}, timedelta(days=7))
    return {"message": "PIN updated successfully", "access_token": new_token}

@app.post("/api/auth/reset-pin")
def reset_pin(body: ResetPinRequest, request: Request):
    check_rate_limit(request, limit=3, window=60, scope="reset-pin")
    try:
        payload = jwt.decode(body.token, SECRET_KEY, algorithms=[ALGORITHM])

        if payload.get("role") != "reset":

            raise HTTPException(status_code=400, detail="Invalid token type")

        phone = payload.get("phone")

        

        db_cust = get_customer(phone)

        if not db_cust:
            raise HTTPException(status_code=404, detail="Customer not found")

        # Enforce single-use reset token via token_version check
        if int(db_cust.get("token_version") or 0) != int(payload.get("tv", -1)):
            raise HTTPException(status_code=400, detail="Reset token has already been used or invalidated")

        new_pin_hash = hash_pin(body.new_pin)

        create_or_update_customer(phone, pin_hash=new_pin_hash, bump_token_version=True)

        

        return {"message": "PIN reset successful. You can now log in."}

        

    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=400, detail="Reset token expired")
    except HTTPException:
        raise
    except jwt.PyJWTError:
        raise HTTPException(status_code=400, detail="Invalid token")



@app.websocket("/ws/{channel}")
async def websocket_endpoint(websocket: WebSocket, channel: str):
    if channel not in ("customer", "admin"):
        await websocket.close(code=4000)
        return

    customer_phone = None
    token = websocket.query_params.get("token", "")
    # Require valid admin JWT on /ws/admin
    if channel == "admin":
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            if payload.get("role") != "admin":
                await websocket.close(code=1008)
                return
        except jwt.PyJWTError:
            await websocket.close(code=1008)
            return
    elif token:
        # Optional customer auth: binds socket to customer's own order updates
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            if payload.get("role") == "customer" and payload.get("phone"):
                customer_phone = payload.get("phone")
        except jwt.PyJWTError:
            customer_phone = None

    await manager.connect(websocket, channel, phone=customer_phone)
    try:
        while True:
            msg = await websocket.receive_text()
            if len(msg) > 4096:
                await websocket.close(code=1009)
                break
    except WebSocketDisconnect:
        manager.disconnect(websocket, channel)



@app.get("/health")
def health_check():
    try:
        from database import get_connection, release_connection
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        finally:
            release_connection(conn)
        return {"status": "healthy", "database": "connected"}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unhealthy", "database": "disconnected"})



# ── Favorites ────────────────────────────────────────────────



@app.get("/api/favorites", response_model=List[ProductOut])

def list_favorites(request: Request, customer: dict = Depends(get_current_customer)):

    check_rate_limit(request, limit=60, window=60, scope="favorites")

    phone = customer.get("phone")

    favorite_ids = get_favorites(phone)

    all_prods = {p['id']: p for p in get_all_products() if p.get("is_visible", True)}

    result = [all_prods[fid] for fid in favorite_ids if fid in all_prods]

    return result



@app.post("/api/favorites/{product_id}")

def toggle_favorite(product_id: int, request: Request, customer: dict = Depends(get_current_customer)):

    check_rate_limit(request, limit=30, window=60, scope="favorites-toggle")

    phone = customer.get("phone")

    # Check if it exists and toggle

    current_favs = get_favorites(phone)

    if product_id in current_favs:

        remove_favorite(phone, product_id)

        return {"action": "removed", "product_id": product_id}

    else:

        add_favorite(phone, product_id)

        return {"action": "added", "product_id": product_id}



# ── Recommendations ──────────────────────────────────────────



@app.get("/api/recommendations", response_model=List[ProductOut])

def get_recommendations(request: Request, customer: dict = Depends(get_current_customer)):

    """Personalized recommendations for logged-in users."""

    check_rate_limit(request, limit=30, window=60, scope="recommendations")

    phone = customer.get("phone")

    return get_personalized_recommendations(phone, limit=12)



@app.get("/api/trending", response_model=List[ProductOut])

def get_trending(request: Request):

    """Public trending products for guest/all users."""

    check_rate_limit(request, limit=30, window=60, scope="trending")

    return get_trending_products(limit=12)

class FBTRequest(BaseModel):
    product_ids: List[int]

@app.post("/api/recommendations/frequently-bought-together", response_model=List[ProductOut])
def get_fbt_recs(request: Request, body: FBTRequest):
    """Fetch cross-sell recommendations based on items in the current cart."""
    check_rate_limit(request, limit=60, window=60, scope="fbt-recs")
    return get_frequently_bought_together(body.product_ids, limit=4)

@app.get("/api/recommendations/reorder", response_model=List[ProductOut])
def get_reorder_reminders_route(request: Request, customer: dict = Depends(get_current_customer)):
    """Fetch cyclical grocery reorder recommendations for a logged-in user."""
    check_rate_limit(request, limit=30, window=60, scope="reorder-recs")
    phone = customer.get("phone")
    return get_smart_reorder_reminders(phone, limit=6)

@app.get("/api/recommendations/similar/{product_id}", response_model=List[ProductOut])
def get_similar_products_route(product_id: int, request: Request):
    """Fetch semantic title-matched similar products in the same category."""
    check_rate_limit(request, limit=60, window=60, scope="similar-recs")
    return get_similar_products(product_id, limit=6)




@app.get("/api/admin/available-images")

def list_available_images(admin: dict = Depends(get_current_admin)):

    """Recursively list all images in the Supabase products bucket."""

    if not SUPABASE_KEY:

        print("ERROR: SUPABASE_SERVICE_ROLE_KEY not set")

        return {"images": []}

    

    all_images = []

    

    def fetch_recursive(prefix=""):

        offset = 0

        page_size = 1000

        while True:

            url = f"{SUPABASE_URL}/storage/v1/object/list/{BUCKET_NAME}"

            headers = {

                "Authorization": f"Bearer {SUPABASE_KEY}",

                "Content-Type": "application/json"

            }

            payload = {

                "prefix": prefix,

                "limit": page_size,

                "offset": offset,

                "sortBy": {"column": "name", "order": "asc"}

            }

            try:

                response = requests.post(url, headers=headers, json=payload, timeout=15)

                if response.status_code != 200:

                    print(f"Supabase Storage Error: {response.status_code} - {response.text}")

                    break

                items = response.json()

                if not items:

                    break

                for item in items:

                    name = item.get("name")

                    if not name: continue

                    full_path = f"{prefix}{name}"

                    if item.get("id"): # It's a file

                        if name.lower().endswith(('.webp', '.jpg', '.jpeg', '.png')):

                            all_images.append(full_path)

                    else: # It's a folder

                        fetch_recursive(f"{full_path}/")

                if len(items) < page_size:

                    break

                offset += page_size

            except Exception as e:

                print(f"Error in fetch_recursive: {e}")

                break



    try:

        fetch_recursive("")

        print(f"Found {len(all_images)} total images in Supabase")

        return {"images": all_images}

    except Exception as e:

        print(f"Exception in list_available_images: {str(e)}")

        return {"images": []}



        

    except Exception as e:

        print(f"Exception in list_available_images: {str(e)}")

        return {"images": []}


# ── Category Management Endpoints ─────────────────────────

@app.get("/api/categories")
def api_get_categories(request: Request):
    check_rate_limit(request, limit=120, window=60, scope="categories-get")
    return get_official_categories()

@app.post("/api/admin/categories/make-official")
def api_make_category_official(body: CategoryMakeOfficial, admin: dict = Depends(get_current_admin)):
    success = make_category_official(body.name, body.emoji, body.color)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to make category official or category already exists")
    invalidate_products_cache()
    return {"message": "Category is now official"}

@app.post("/api/admin/categories/rename")
def api_rename_category(body: CategoryRename, admin: dict = Depends(get_current_admin)):
    success = rename_category(body.old_name, body.new_name)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to rename category")
    invalidate_products_cache()
    return {"message": "Category renamed successfully"}


# ── Store Status / Shutdown API ───────────────────────────

@app.get("/api/store-status", response_model=StoreStatusOut)
def api_get_store_status():
    """Public endpoint for customer app to check if store is in temporary shutdown/maintenance."""
    return get_store_status()


@app.get("/api/admin/store-status", response_model=StoreStatusOut)
def api_admin_get_store_status(admin: dict = Depends(get_current_admin)):
    """Admin endpoint to get current store shutdown status and settings."""
    return get_store_status()


@app.post("/api/admin/store-status", response_model=StoreStatusOut)
async def api_admin_set_store_status(body: StoreStatusUpdate, admin: dict = Depends(get_current_admin)):
    """Admin endpoint to toggle temporary shutdown switch and update custom apology/announcement message."""
    updated = update_store_status(
        is_shutdown=body.is_shutdown,
        title=body.title,
        message=body.message
    )
    await asyncio.to_thread(log_admin_audit, "update_store_status", "store", "shutdown", {"is_shutdown": updated["is_shutdown"], "title": updated["title"]})
    # Broadcast to all active clients (customers and admin)
    await manager.broadcast_all({
        "type": "store_status_changed",
        "is_shutdown": updated["is_shutdown"],
        "title": updated["title"],
        "message": updated["message"]
    })
    return updated


@app.post("/api/catalog/match-list")
def api_match_grocery_list(body: MatchListRequest, request: Request):
    """Deterministically match pasted WhatsApp/text grocery list lines against live catalog."""
    check_rate_limit(request, limit=30, window=60, scope="match-list")
    products = get_cached_products()
    matches = match_grocery_list(body.text, products, max_lines=40)
    return {
        "matches": matches,
        "matched_count": sum(1 for m in matches if m["status"] == "matched"),
        "total_lines": len(matches),
    }


# ── Saved Monthly Grocery Baskets / Shopping Lists (P1) ──────

@app.get("/api/lists")
def api_get_shopping_lists(customer_token: dict = Depends(get_current_customer)):
    phone = customer_token.get("phone")
    return {"lists": get_shopping_lists(phone)}


@app.post("/api/lists", status_code=201)
def api_create_shopping_list(body: ShoppingListCreate, request: Request, customer_token: dict = Depends(get_current_customer)):
    check_rate_limit(request, limit=20, window=60, scope="shopping-lists")
    phone = customer_token.get("phone")
    items = [it.model_dump() for it in body.items]
    created = create_shopping_list(phone, body.name, items)
    return created


@app.patch("/api/lists/{list_id}")
def api_update_shopping_list(list_id: int, body: ShoppingListUpdate, customer_token: dict = Depends(get_current_customer)):
    phone = customer_token.get("phone")
    items = [it.model_dump() for it in body.items] if body.items is not None else None
    ok = update_shopping_list(phone, list_id, name=body.name, items=items)
    if not ok:
        raise HTTPException(status_code=404, detail="Shopping list not found")
    return {"message": "List updated"}


@app.delete("/api/lists/{list_id}")
def api_delete_shopping_list(list_id: int, customer_token: dict = Depends(get_current_customer)):
    phone = customer_token.get("phone")
    if not delete_shopping_list(phone, list_id):
        raise HTTPException(status_code=404, detail="Shopping list not found")
    return {"message": "List deleted"}


@app.post("/api/lists/from-order/{order_token}", status_code=201)
def api_create_list_from_order(order_token: str, customer_token: dict = Depends(get_current_customer)):
    phone = customer_token.get("phone")
    order = get_order_by_token(order_token)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("phone") != phone:
        raise HTTPException(status_code=403, detail="Unauthorized")
    try:
        raw_items = json.loads(order.get("items_json") or "[]")
    except Exception:
        raw_items = []
    parsed = [
        {"product_id": int(it.get("product_id") or it.get("id")), "quantity": max(1, min(100, int(it.get("quantity") or 1)))}
        for it in raw_items
        if it.get("product_id") or it.get("id")
    ]
    if not parsed:
        raise HTTPException(status_code=400, detail="Order has no items to save")
    list_name = f"Order #{order_token} Basket"
    return create_shopping_list(phone, list_name, parsed)


# ── Admin Analytics & Audit Log Endpoints (Wave 4) ───────────

@app.get("/api/admin/analytics/summary")
def api_admin_analytics_summary(days: int = 30, admin: dict = Depends(get_current_admin)):
    """Return real IST-aware sales, AOV, payment split, top SKUs, and catalog health metrics."""
    safe_days = max(1, min(int(days or 30), 365))
    return get_analytics_summary(days=safe_days)


@app.get("/api/admin/analytics/export.csv")
def api_admin_analytics_export_csv(days: int = 30, admin: dict = Depends(get_current_admin)):
    """Export orders from the last N days as a downloadable CSV."""
    safe_days = max(1, min(int(days or 30), 365))
    ist = timezone(timedelta(hours=5, minutes=30))
    cutoff = (datetime.now(ist) - timedelta(days=safe_days - 1)).date()
    orders = get_all_orders()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["token", "timestamp", "status", "payment_method", "payment_status", "delivery_type", "phone_last4", "total"])
    for o in orders:
        ts = str(o.get("timestamp") or "")
        try:
            d = datetime.strptime(ts[:10], "%Y-%m-%d").date() if len(ts) >= 10 else None
        except ValueError:
            d = None
        if d and d < cutoff:
            continue
        phone = str(o.get("phone") or "")
        phone_last4 = f"****{phone[-4:]}" if len(phone) >= 4 else "****"
        writer.writerow([
            o.get("token", ""),
            ts,
            o.get("status", ""),
            o.get("payment_method", "cod"),
            o.get("payment_status", "pending"),
            o.get("delivery_type", "pickup"),
            phone_last4,
            f"{float(o.get('total') or 0.0):.2f}",
        ])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="kgs-orders-{safe_days}d.csv"'},
    )


@app.get("/api/admin/audit-logs")
def api_admin_audit_logs(limit: int = 50, admin: dict = Depends(get_current_admin)):
    """Return recent admin audit trail entries."""
    return {"logs": get_admin_audit_logs(limit=limit)}


# ── Jarvis Admin SuperBot Endpoints ──────────────────────────

@app.post("/api/admin/jarvis/command")
async def api_jarvis_command(body: JarvisCommandRequest, request: Request, admin: dict = Depends(get_current_admin)):
    """Process a bilingual (Hindi / Hinglish / English) voice or text admin command."""
    check_rate_limit(request, limit=120, window=60, scope="admin-jarvis")
    products = get_cached_products()
    official_cats = [c.get("name", "") for c in get_official_categories() if c.get("name")]
    orders = []
    if any(k in body.command.lower() for k in ("sale", "revenue", "order", "kamai", "pending", "processing", "overview", "summary", "stats", "आज", "सेल", "ऑर्डर")):
        try:
            orders = get_all_orders()
        except Exception:
            orders = []

    plan = await asyncio.to_thread(
        plan_jarvis_action,
        command_text=body.command,
        products=products,
        official_categories=official_cats,
        override_product_id=body.override_product_id,
        orders=orders,
        context_product_ids=body.context_product_ids,
        context_label=body.context_label,
    )
    status = plan.get("status")
    lang = plan.get("language", detect_language(body.command))
    hi = lang in ("hi", "hinglish")

    # 0. Clear context window memory
    if status == "clear_memory":
        msg = "Memory clear kar di! Ab naya command boliye." if hi else "Context memory cleared! Ready for a fresh command."
        return {
            "status": "memory_cleared",
            "reply": msg,
            "language": lang,
            "context_product_ids": [],
            "context_label": "",
        }

    # 1. Undo / Wrong
    if status == "undo":
        reverted = undo_jarvis_log(body.last_log_id)
        if not reverted:
            msg = "Undo karne ke liye koi pichla action nahi mila." if hi else "Nothing to undo right now."
            return {"status": "no_undo", "reply": msg, "language": lang}
        invalidate_products_cache()
        reverted_ids = reverted.get("reverted_product_ids", [])
        await _broadcast_catalog_update("jarvis_undo", reverted_ids, f"Reverted: {reverted.get('summary', '')}")
        msg = (
            f"Wapas pehle jaisa kar diya! ({reverted.get('summary', '')})"
            if hi else
            f"Reverted! Restored previous values ({reverted.get('summary', '')})."
        )
        return {
            "status": "undone",
            "reply": msg,
            "language": lang,
            "log": reverted,
            "reverted_product_ids": reverted_ids,
            "changes": reverted.get("changes", []),
        }

    # 2. "Not this one" / "Ye wala nahi" -> revert & show alternatives
    if status == "not_this":
        reverted = None
        reverted_ids = []
        if body.last_log_id is not None:
            reverted = undo_jarvis_log(body.last_log_id)
            if reverted:
                invalidate_products_cache()
                reverted_ids = reverted.get("reverted_product_ids", [])
                await _broadcast_catalog_update("jarvis_undo", reverted_ids, f"Reverted wrong match: {reverted.get('summary', '')}")
        alts = body.last_alternatives or []
        if alts:
            msg = (
                f"Theek hai, wapas kar diya! Kya inme se koi wala hai? Boliye 'number 1', 'number 2', ya click kijiye."
                if hi else
                "Got it, reverted! Did you mean one of these? Say 'number 1', 'number 2', or tap to apply."
            )
            return {
                "status": "disambiguate",
                "reply": msg,
                "language": lang,
                "alternatives": alts,
                "original_command": body.last_command or "",
                "reverted_product_ids": reverted_ids,
            }
        msg = (
            "Theek hai, wapas kar diya. Koi aur matching product nahi mila — thoda clear naam boliye."
            if hi else
            "Reverted! No other close matches found — try specifying the full product name or size."
        )
        return {
            "status": "undone" if reverted else "no_undo",
            "reply": msg,
            "language": lang,
            "reverted_product_ids": reverted_ids,
        }

    # 3. Select numbered candidate ("number 2" / "dusra wala")
    if status == "select_candidate":
        idx = int(plan["parsed"].get("selection_index", 1))
        alts = body.last_alternatives or []
        if not alts or idx < 1 or idx > len(alts):
            msg = (
                f"Option #{idx} available nahi hai. Kripya list me se number boliye ya click kijiye."
                if hi else
                f"Option #{idx} isn't in the list. Please pick one of the shown options."
            )
            return {"status": "unknown", "reply": msg, "language": lang, "alternatives": alts}
        chosen = alts[idx - 1]
        if not isinstance(chosen, dict) or "id" not in chosen:
            return {"status": "unknown", "reply": "Invalid selection.", "language": lang}
        chosen_id = int(chosen["id"])
        orig_cmd = body.last_command or ""
        if not orig_cmd:
            msg = "Pehle wala command yaad nahi hai. Dobara boliye." if hi else "No pending command to apply to that item. Please repeat your command."
            return {"status": "unknown", "reply": msg, "language": lang}
        re_plan = plan_jarvis_action(
            command_text=orig_cmd,
            products=products,
            official_categories=official_cats,
            override_product_id=chosen_id,
        )
        if re_plan.get("changes"):
            remaining_alts = [a for a in alts if int(a["id"]) != chosen_id]
            log = apply_jarvis_batch(
                command_text=f"{orig_cmd} [selected #{idx}: {chosen.get('name', '')}]",
                language=lang,
                action_type=re_plan["parsed"].get("intent", "price_change"),
                summary=re_plan.get("summary", ""),
                changes=re_plan["changes"],
            )
            if log:
                invalidate_products_cache()
                updated_ids = [int(c["product_id"]) for c in re_plan["changes"]]
                await _broadcast_catalog_update("jarvis", updated_ids, re_plan.get("summary", ""))
                return {
                    "status": "applied",
                    "language": lang,
                    "log": log,
                    "summary": re_plan.get("summary", ""),
                    "reply": re_plan.get("reply", ""),
                    "changes": re_plan["changes"],
                    "warnings": re_plan.get("warnings", []),
                    "alternatives": remaining_alts,
                    "updated_product_ids": updated_ids,
                    "original_command": orig_cmd,
                }
        return {
            "status": re_plan.get("status", "no_change"),
            "language": lang,
            "reply": re_plan.get("reply", "No change made."),
            "changes": [],
            "alternatives": alts,
        }

    # 4. Confirm safety-paused batch ("yes" / "haan" / "pakka")
    if status == "confirm":
        if body.pending_changes:
            safe_pending = _sanitize_jarvis_changes(body.pending_changes)
            if not safe_pending:
                msg = "Confirm karne ke liye koi valid pending change nahi hai." if hi else "No valid pending changes waiting for confirmation."
                return {"status": "ack", "reply": msg, "language": lang}
            log = await asyncio.to_thread(
                apply_jarvis_batch,
                command_text=body.pending_command or body.command,
                language=lang,
                action_type=body.pending_action_type or "price_change",
                summary=body.pending_summary or f"Updated {len(safe_pending)} products",
                changes=safe_pending,
            )
            if log:
                invalidate_products_cache()
                updated_ids = [int(c["product_id"]) for c in log.get("changes", [])]
                await asyncio.to_thread(log_admin_audit, "jarvis_confirm", "product_batch", str(log.get("id", "")), {"count": len(updated_ids), "summary": log["summary"]})
                await _broadcast_catalog_update("jarvis", updated_ids, log["summary"])
                msg = (
                    f"Pakka! {len(updated_ids)} products update kar diye. Galat ho to boliye 'undo'."
                    if hi else
                    f"Confirmed! Updated {len(updated_ids)} products live. Say 'undo' anytime to revert."
                )
                return {
                    "status": "applied",
                    "language": lang,
                    "log": log,
                    "summary": log["summary"],
                    "reply": msg,
                    "changes": log.get("changes", safe_pending),
                    "updated_product_ids": updated_ids,
                    "alternatives": [],
                }
        msg = "Confirm karne ke liye koi pending change nahi hai." if hi else "Nothing waiting for confirmation."
        return {"status": "ack", "reply": msg, "language": lang}

    # 5. Acknowledge ("good" / "badhiya" / "thanks")
    if status == "ack":
        msg = "Badhiya boss! Sab live save ho gaya." if hi else "Great! Everything is saved and live."
        return {"status": "ack", "reply": msg, "language": lang}

    # 6. Auto-apply or safety-pause
    if status in ("ready_to_apply", "needs_confirm"):
        should_apply = (status == "ready_to_apply" and body.auto_apply) or body.force_apply
        if should_apply:
            log = apply_jarvis_batch(
                command_text=body.command,
                language=lang,
                action_type=plan["parsed"].get("intent", "price_change"),
                summary=plan.get("summary", ""),
                changes=plan["changes"],
            )
            if not log:
                raise HTTPException(status_code=500, detail="Failed to apply changes to database")
            invalidate_products_cache()
            updated_ids = [int(c["product_id"]) for c in plan["changes"]]
            await _broadcast_catalog_update("jarvis", updated_ids, plan.get("summary", ""))
            return {
                "status": "applied",
                "language": lang,
                "engine": plan["parsed"].get("engine", "builtin"),
                "confidence": plan.get("confidence", 0),
                "chain_count": plan.get("chain_count", 1),
                "log": log,
                "summary": plan.get("summary", ""),
                "reply": plan.get("reply", ""),
                "changes": plan["changes"],
                "warnings": plan.get("warnings", []),
                "alternatives": plan.get("alternatives", []),
                "updated_product_ids": updated_ids,
                "original_command": body.command,
                "used_memory": plan.get("used_memory", False),
                "context_product_ids": plan.get("context_product_ids", []),
                "context_label": plan.get("context_label", ""),
                "navigate_tab": plan.get("navigate_tab"),
                "navigate_label": plan.get("navigate_label"),
                "filter_category": plan.get("filter_category", ""),
                "filter_search": plan.get("filter_search", ""),
            }
        # Needs owner confirmation (large batch or >50% jump or auto_apply=False)
        return {
            "status": "needs_confirm",
            "language": lang,
            "engine": plan["parsed"].get("engine", "builtin"),
            "confidence": plan.get("confidence", 0),
            "chain_count": plan.get("chain_count", 1),
            "action_type": plan["parsed"].get("intent", "price_change"),
            "summary": plan.get("summary", ""),
            "reply": plan.get("reply", ""),
            "changes": plan["changes"],
            "warnings": plan.get("warnings", []),
            "alternatives": plan.get("alternatives", []),
            "original_command": body.command,
            "used_memory": plan.get("used_memory", False),
            "context_product_ids": plan.get("context_product_ids", []),
            "context_label": plan.get("context_label", ""),
            "navigate_tab": plan.get("navigate_tab"),
            "navigate_label": plan.get("navigate_label"),
            "filter_category": plan.get("filter_category", ""),
            "filter_search": plan.get("filter_search", ""),
        }

    # 7. navigate / analytics / lookup / not_found / no_change / unknown / empty
    return {
        "status": status,
        "language": lang,
        "engine": plan.get("parsed", {}).get("engine", "builtin"),
        "confidence": plan.get("confidence", 0),
        "analytics_type": plan.get("analytics_type"),
        "kpis": plan.get("kpis", []),
        "reply": plan.get("reply", ""),
        "matches": plan.get("matches", []),
        "changes": plan.get("changes", []),
        "warnings": plan.get("warnings", []),
        "alternatives": plan.get("alternatives", []),
        "used_memory": plan.get("used_memory", False),
        "context_product_ids": plan.get("context_product_ids", []),
        "context_label": plan.get("context_label", ""),
        "navigate_tab": plan.get("navigate_tab"),
        "navigate_label": plan.get("navigate_label"),
        "filter_category": plan.get("filter_category", ""),
        "filter_search": plan.get("filter_search", ""),
    }


def _sanitize_jarvis_changes(changes: list) -> list:
    """Validate every client-supplied Jarvis diff field through ProductUpdate."""
    sanitized = []
    for ch in changes or []:
        if not isinstance(ch, dict) or "product_id" not in ch or not isinstance(ch.get("after"), dict):
            continue
        try:
            pid = int(ch["product_id"])
            if pid <= 0:
                continue
            validated = ProductUpdate(**ch["after"]).model_dump(exclude_unset=True)
            if not validated:
                continue
            sanitized.append({
                "product_id": pid,
                "product_name": str(ch.get("product_name", ""))[:100],
                "unit": str(ch.get("unit", ""))[:20],
                "after": validated,
            })
        except Exception as val_err:
            raise HTTPException(status_code=422, detail=f"Invalid Jarvis change for product {ch.get('product_id')}: {val_err}")
    return sanitized


async def _broadcast_catalog_update(source: str, product_ids: list, summary: str):
    """Send detailed summary only to admin; send minimal refresh ping to public customers."""
    await manager.broadcast("admin", {
        "type": "products_updated",
        "source": source,
        "product_ids": product_ids,
        "summary": summary,
    })
    await manager.broadcast("customer", {"type": "products_updated"})


@app.post("/api/admin/jarvis/apply")
async def api_jarvis_apply(body: JarvisApplyRequest, admin: dict = Depends(get_current_admin)):
    """Apply an explicit confirmed list of product diffs from Jarvis UI (server-validated)."""
    safe_changes = _sanitize_jarvis_changes(body.changes)
    if not safe_changes:
        raise HTTPException(status_code=400, detail="No valid changes to apply")
    log = await asyncio.to_thread(
        apply_jarvis_batch,
        command_text=body.command_text,
        language=body.language,
        action_type=body.action_type,
        summary=body.summary or f"Updated {len(safe_changes)} products",
        changes=safe_changes,
    )
    if not log:
        raise HTTPException(status_code=400, detail="No valid changes to apply")
    invalidate_products_cache()
    updated_ids = [int(c["product_id"]) for c in log.get("changes", [])]
    await asyncio.to_thread(log_admin_audit, "jarvis_apply", "product_batch", str(log.get("id", "")), {"count": len(updated_ids), "summary": log["summary"]})
    await _broadcast_catalog_update("jarvis", updated_ids, log["summary"])
    return {
        "status": "applied",
        "log": log,
        "updated_product_ids": updated_ids,
        "summary": log["summary"],
        "reply": f"Applied {len(updated_ids)} updates live! Say 'undo' anytime to revert.",
    }


@app.post("/api/admin/jarvis/undo")
async def api_jarvis_undo(body: JarvisUndoRequest, admin: dict = Depends(get_current_admin)):
    """Undo a specific Jarvis batch log (or latest applied batch)."""
    reverted = undo_jarvis_log(body.log_id)
    if not reverted:
        raise HTTPException(status_code=404, detail="No applied Jarvis action found to undo")
    invalidate_products_cache()
    reverted_ids = reverted.get("reverted_product_ids", [])
    await _broadcast_catalog_update("jarvis_undo", reverted_ids, f"Reverted: {reverted.get('summary', '')}")
    return {
        "status": "undone",
        "log": reverted,
        "reverted_product_ids": reverted_ids,
        "reply": f"Reverted: {reverted.get('summary', '')}",
    }


@app.get("/api/admin/jarvis/history")
def api_jarvis_history(limit: int = 25, admin: dict = Depends(get_current_admin)):
    """Fetch recent Jarvis SuperBot action logs."""
    return get_jarvis_logs(limit=min(max(limit, 1), 100))


# ── Mount Modular Routers (Auth v2 + WhatsApp Webhooks + AI Analyst) ───
app.include_router(build_auth_v2_router(check_rate_limit, create_access_token, get_current_customer, decode_customer_jwt))
app.include_router(build_whatsapp_router(get_current_admin))
app.include_router(build_ai_agent_router(get_current_admin, check_rate_limit))


# ── Serve Frontend ────────────────────────────────────────

# Check if dist exists and mount it

DIST_PATH = os.path.join(os.path.dirname(__file__), "frontend", "dist")

if os.path.exists(DIST_PATH):

    print(f"Serving frontend from: {DIST_PATH}")

    import mimetypes

    class UTF8StaticFiles(StaticFiles):
        def file_response(self, *args, **kwargs):
            response = super().file_response(*args, **kwargs)
            content_type = response.headers.get("content-type", "")
            if (
                content_type.startswith("text/") 
                or "javascript" in content_type 
                or "json" in content_type 
                or "svg" in content_type
            ) and "charset" not in content_type:
                response.headers["content-type"] = f"{content_type}; charset=utf-8"
            return response

    app.mount("/assets", UTF8StaticFiles(directory=os.path.join(DIST_PATH, "assets")), name="assets")

    

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        # If the path starts with api/, it's a 404 for API
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
            
        # Check if requested file exists in dist (with path traversal containment check)
        dist_real = os.path.realpath(DIST_PATH)
        file_path = os.path.realpath(os.path.join(DIST_PATH, full_path))
        if full_path and file_path.startswith(dist_real + os.sep) and os.path.exists(file_path) and os.path.isfile(file_path):
            headers = {}
            if full_path == "sw.js":
                headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                headers["Pragma"] = "no-cache"
                headers["Expires"] = "0"
            
            content_type, _ = mimetypes.guess_type(file_path)
            media_type = content_type
            if content_type and (
                content_type.startswith("text/") 
                or "javascript" in content_type 
                or "json" in content_type 
                or "svg" in content_type
            ) and "charset" not in content_type:
                media_type = f"{content_type}; charset=utf-8"
                
            return FileResponse(file_path, headers=headers, media_type=media_type)
            
        index_file = os.path.join(DIST_PATH, "index.html")
        headers = {
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
        return FileResponse(index_file, headers=headers, media_type="text/html; charset=utf-8")

else:

    print(f"Frontend dist not found at {DIST_PATH}. Frontend will not be served.")



if __name__ == "__main__":

    port = int(os.getenv("PORT", 8000))

    uvicorn.run(app, host="0.0.0.0", port=port)
