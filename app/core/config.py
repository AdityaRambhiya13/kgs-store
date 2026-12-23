"""Centralized backend configuration and origin allowlist helpers."""
import os
import re
from typing import List


def get_env_name() -> str:
    return os.getenv("ENV", os.getenv("RAILWAY_ENVIRONMENT", "development")).lower()


def is_production() -> bool:
    return get_env_name() in ("production", "prod")


def get_allowed_origins(prod: bool) -> List[str]:
    origins = [
        "https://ketanstores.in",
        "https://www.ketanstores.in",
        "https://kgs-store.vercel.app",
        "https://kgs-store-admin.vercel.app",
    ]
    if not prod:
        origins.extend([
            "http://localhost:5173",
            "http://localhost:3000",
            "http://127.0.0.1:5173",
        ])
    env_origins = [
        o.strip().rstrip("/")
        for o in os.getenv("ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    ]
    return list(dict.fromkeys(origins + env_origins))


def is_allowed_origin(origin: str, allowed_origins: List[str], prod: bool) -> bool:
    if not origin:
        return False
    clean = origin.rstrip("/")
    if clean in allowed_origins:
        return True
    if not prod and re.fullmatch(r"http://(localhost|127\.0\.0\.1):\d+", clean):
        return True
    return False


def get_store_config() -> dict:
    raw_pins = os.getenv("SERVICEABLE_PINCODES", "421202,421201,421203")
    pincodes = [p.strip() for p in raw_pins.split(",") if re.fullmatch(r"\d{6}", p.strip())]
    raw_slots = os.getenv("DELIVERY_SLOTS", "09:00-12:00,13:00-17:00,17:30-21:00")
    slots = [s.strip() for s in raw_slots.split(",") if s.strip()]
    free_threshold = float(os.getenv("FREE_DELIVERY_THRESHOLD", "1000"))
    delivery_fee = float(os.getenv("DELIVERY_FEE", "40"))
    return {
        "serviceable_pincodes": pincodes or ["421202", "421201", "421203"],
        "delivery_slots": slots or ["09:00-12:00", "13:00-17:00", "17:30-21:00"],
        "free_delivery_threshold": free_threshold,
        "delivery_fee": delivery_fee,
        "store_hours": "9:00 AM – 10:00 PM (Mon–Sun)",
    }
