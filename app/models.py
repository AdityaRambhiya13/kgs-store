# ============================================================
# models.py — Pydantic Models for Validation
# ============================================================
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Literal
import re
import html


def validate_safe_url(v: Optional[str]) -> Optional[str]:
    if not isinstance(v, str):
        return v
    s = v.strip()
    if not s:
        return s
    if re.match(r"^(https?://|/)", s, re.IGNORECASE):
        return s
    raise ValueError("image_url must start with http://, https://, or /")

def sanitize_text(v: str) -> str:
    if not isinstance(v, str): return v
    v = re.sub(r'<[^>]*>', '', v)
    return html.escape(v.strip())

def clean_phone(v: str) -> str:
    """Standardize Indian phone numbers to 10 digits."""
    if not v: return v
    # Remove all non-digit characters
    cleaned = re.sub(r"\D", "", v)
    # If starts with 91 and is 12 digits, remove 91
    if cleaned.startswith("91") and len(cleaned) == 12:
        cleaned = cleaned[2:]
    # If starts with 0 and is 11 digits, remove 0
    elif cleaned.startswith("0") and len(cleaned) == 11:
        cleaned = cleaned[1:]
    return cleaned

class CartItem(BaseModel):
    product_id: int = Field(..., gt=0)
    name: str = Field(..., min_length=1, max_length=100)
    price: float = Field(..., gt=0)
    quantity: int = Field(..., ge=1, le=100)
    unit: str = "kg"

    @field_validator("name")
    @classmethod
    def sanitize_name(cls, v):
        return sanitize_text(v)

class AddressDetail(BaseModel):
    flat_no: str = Field(..., min_length=1, max_length=100)
    building_name: str = Field(..., min_length=1, max_length=100)
    road_name: str = Field(..., min_length=1, max_length=100)
    area_name: str = Field(..., min_length=1, max_length=100)
    landmark: Optional[str] = Field(None, max_length=100)
    pincode: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")

class OrderCreate(BaseModel):
    items: List[CartItem] = Field(..., min_length=1, max_length=100)
    total: float = Field(..., gt=0, allow_inf_nan=False)
    delivery_type: Literal["pickup", "delivery"] = "pickup"
    delivery_time: Literal["same_day", "next_day"] = "same_day"
    delivery_slot: Optional[str] = Field(None, max_length=40)
    substitution_pref: Literal["call_me", "best_match", "refund"] = "call_me"
    delivery_note: Optional[str] = Field(None, max_length=200)
    customer_gstin: Optional[str] = Field(None, max_length=15)
    address: Optional[AddressDetail] = None
    save_as_home: bool = False
    payment_method: Literal["upi", "cod"] = "cod"

    @field_validator("delivery_note")
    @classmethod
    def sanitize_note(cls, v):
        return sanitize_text(v) if v else None

    @field_validator("customer_gstin")
    @classmethod
    def validate_gstin(cls, v):
        if not v or not v.strip():
            return None
        clean = v.strip().upper()
        if not re.fullmatch(r"^[0-9A-Z]{15}$", clean):
            raise ValueError("GSTIN must be 15 alphanumeric characters")
        return clean

class PaymentRefUpdate(BaseModel):
    payment_ref: str = Field(..., min_length=8, max_length=24, pattern=r"^[A-Za-z0-9]+$")

class OrderOut(BaseModel):
    id: int
    token: str
    phone: str
    customer_name: Optional[str] = None
    items_json: str
    status: str
    total: float
    timestamp: str
    delivery_type: str = "pickup"
    delivery_time: str = "same_day"
    delivery_slot: Optional[str] = None
    substitution_pref: str = "call_me"
    payment_ref: Optional[str] = None
    delivery_note: Optional[str] = None
    customer_gstin: Optional[str] = None
    address: Optional[str] = None
    delivery_otp: Optional[str] = None
    delivered_at: Optional[str] = None

class OrderStatusUpdate(BaseModel):
    status: str = Field(..., pattern=r"^(Processing|Ready for Pickup|Delivered|Cancelled)$")
    otp: Optional[str] = Field(None, min_length=4, max_length=4, pattern=r"^\d{4}$")

    @field_validator("status", "otp")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v

class ProductOut(BaseModel):
    id: int
    name: str
    price: float
    mrp: float = 0.0
    description: str
    image_url: str
    category: str
    sub_category: str = ""
    base_name: str = ""
    unit: str = "kg"
    is_visible: bool = True
    in_stock: bool = True
    is_newly_launched: bool = False
    display_order: int = 0
    stock_qty: Optional[int] = None
    low_stock_threshold: int = 5

class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    price: float = Field(..., gt=0, allow_inf_nan=False)
    mrp: float = Field(0.0, ge=0, allow_inf_nan=False)
    description: str = Field(..., max_length=500)
    image_url: str = Field(..., max_length=500)
    category: str = Field(..., min_length=1, max_length=50)
    sub_category: Optional[str] = Field("", max_length=100)
    base_name: Optional[str] = Field("", max_length=100)
    unit: str = Field("kg", max_length=20)
    is_visible: bool = True
    in_stock: bool = True
    is_newly_launched: bool = False
    display_order: int = 0
    stock_qty: Optional[int] = Field(None, ge=0)
    low_stock_threshold: int = Field(5, ge=0)

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, v):
        return validate_safe_url(v)

    @field_validator("name", "description", "category", "sub_category", "base_name", "unit")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v

class ProductUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    price: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    mrp: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    description: Optional[str] = Field(None, max_length=500)
    image_url: Optional[str] = Field(None, max_length=500)
    category: Optional[str] = Field(None, min_length=1, max_length=50)
    sub_category: Optional[str] = Field(None, max_length=100)
    base_name: Optional[str] = Field(None, max_length=100)
    unit: Optional[str] = Field(None, max_length=20)
    is_visible: Optional[bool] = None
    in_stock: Optional[bool] = None
    is_newly_launched: Optional[bool] = None
    display_order: Optional[int] = None
    stock_qty: Optional[int] = Field(None, ge=0)
    low_stock_threshold: Optional[int] = Field(None, ge=0)
    cost_price: Optional[float] = Field(None, ge=0, allow_inf_nan=False)

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, v):
        return validate_safe_url(v)

    @field_validator("name", "description", "category", "sub_category", "base_name", "unit")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v

class ShoppingListItemIn(BaseModel):
    product_id: int = Field(..., gt=0)
    quantity: int = Field(1, ge=1, le=100)

class ShoppingListCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    items: List[ShoppingListItemIn] = Field(default_factory=list, max_length=100)

    @field_validator("name")
    @classmethod
    def sanitize_list_name(cls, v):
        return sanitize_text(v)

class ShoppingListUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=60)
    items: Optional[List[ShoppingListItemIn]] = Field(None, max_length=100)

    @field_validator("name")
    @classmethod
    def sanitize_list_name(cls, v):
        return sanitize_text(v) if v else v

class MatchListRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=3000)

class OTPRequest(BaseModel):
    phone: str = Field(..., description="10-digit Indian phone number")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        cleaned = clean_phone(v)
        if not re.match(r"^[6-9]\d{9}$", cleaned):
            raise ValueError("Invalid Indian phone number. Please enter a valid 10-digit number.")
        return cleaned

class OTPVerifyRequest(BaseModel):
    phone: str = Field(..., description="10-digit Indian phone number")
    otp: Optional[str] = Field(None, min_length=4, max_length=6)
    name: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = Field(None, max_length=500)
    firebase_token: Optional[str] = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        return clean_phone(v)
        
    @field_validator("name", "address")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v

class CustomerOut(BaseModel):
    phone: str
    name: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    created_at: str

class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., description="10-digit Indian phone number")
    pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$", description="4-digit security PIN")
    security_question: str = Field(..., min_length=1, max_length=150)
    security_answer: str = Field(..., min_length=1, max_length=100)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        cleaned = clean_phone(v)
        if not re.match(r"^[6-9]\d{9}$", cleaned):
            raise ValueError("Invalid Indian phone number. Please enter a valid 10-digit number.")
        return cleaned

    @field_validator("name", "security_question", "security_answer")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v

class LoginRequest(BaseModel):
    identifier: str = Field(..., description="Phone number or Email")
    pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$", description="4-digit security PIN")

    @field_validator("identifier")
    @classmethod
    def validate_identifier(cls, v):
        if not v: return v
        # If it looks like an email, just lowercase and strip
        if "@" in v:
            return v.strip().lower()
        # Otherwise, treat as phone number and clean it
        cleaned = clean_phone(v)
        return cleaned

class ForgotPinQuestionRequest(BaseModel):
    phone: str = Field(..., description="10-digit Indian phone number")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        cleaned = clean_phone(v)
        if not re.match(r"^[6-9]\d{9}$", cleaned):
            raise ValueError("Phone number not registered or invalid format")
        return cleaned

class ForgotPinVerifyRequest(BaseModel):
    phone: str = Field(..., description="10-digit Indian phone number")
    security_answer: str = Field(..., min_length=1, max_length=100)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        cleaned = clean_phone(v)
        if not re.match(r"^[6-9]\d{9}$", cleaned):
            raise ValueError("Phone number not registered or invalid format")
        return cleaned

    @field_validator("security_answer")
    @classmethod
    def sanitize_answer(cls, v):
        return sanitize_text(v).strip().lower() if v else v

class ChangePinRequest(BaseModel):
    old_pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")
    new_pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")

class ResetPinRequest(BaseModel):
    token: str = Field(...)
    new_pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")


class CategoryMakeOfficial(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    emoji: Optional[str] = Field("📦", max_length=10)
    color: Optional[str] = Field("#64748b", max_length=20)

    @field_validator("name", "emoji", "color")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v


class CategoryRename(BaseModel):
    old_name: str = Field(..., min_length=1, max_length=50)
    new_name: str = Field(..., min_length=1, max_length=50)

    @field_validator("old_name", "new_name")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v


class ProfileUpdateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    current_pin: Optional[str] = Field(None, min_length=4, max_length=4, pattern=r"^\d{4}$")
    security_question: Optional[str] = Field(None, min_length=1, max_length=150)
    security_answer: Optional[str] = Field(None, min_length=1, max_length=100)

    @field_validator("name", "security_question", "security_answer")
    @classmethod
    def sanitize_inputs(cls, v):
        return sanitize_text(v) if v else v


class AdminResetPinRequest(BaseModel):
    new_pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")




class StoreStatusOut(BaseModel):
    is_shutdown: bool
    title: str
    message: str
    updated_at: str

class StoreStatusUpdate(BaseModel):
    is_shutdown: bool
    title: Optional[str] = Field(None, max_length=120)
    message: Optional[str] = Field(None, max_length=500)

    @field_validator("title", "message")
    @classmethod
    def sanitize_status_text(cls, v):
        return sanitize_text(v) if v else v


class JarvisCommandRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=500)
    auto_apply: bool = True
    force_apply: bool = False
    override_product_id: Optional[int] = None
    last_log_id: Optional[int] = None
    last_command: Optional[str] = None
    last_alternatives: Optional[List[dict]] = None
    pending_command: Optional[str] = None
    pending_action_type: Optional[str] = None
    pending_summary: Optional[str] = None
    pending_changes: Optional[List[dict]] = None
    context_product_ids: Optional[List[int]] = None
    context_label: Optional[str] = None
    conversation_memory: Optional[List[dict]] = None


class JarvisApplyRequest(BaseModel):
    command_text: str = Field(..., min_length=1, max_length=500)
    language: str = "en"
    action_type: str = "price_change"
    summary: str = ""
    changes: List[dict] = Field(..., min_length=1)


class JarvisUndoRequest(BaseModel):
    log_id: Optional[int] = None
