"""Server-side Google Sign-In ID token verification (100% free & unlimited via Google OAuth 2.0)."""
import os
from typing import Optional


def get_google_client_id() -> str:
    return os.getenv("GOOGLE_CLIENT_ID", "").strip()


def is_google_auth_enabled() -> bool:
    return bool(get_google_client_id())


def verify_google_id_token(token: str, client_id: Optional[str] = None) -> dict:
    """Verify a Google Identity Services ID token and return normalized claims.

    Raises ValueError if not configured, token is invalid, or email is unverified.
    """
    audience = (client_id or get_google_client_id()).strip()
    if not audience:
        raise ValueError("Google Sign-In is not configured on the server yet.")
    if not token or len(token) < 20:
        raise ValueError("Missing or malformed Google credential.")

    from google.auth.transport import requests as google_requests  # type: ignore
    from google.oauth2 import id_token  # type: ignore

    claims = id_token.verify_oauth2_token(token, google_requests.Request(), audience)
    if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise ValueError("Invalid Google token issuer.")
    if not claims.get("email_verified"):
        raise ValueError("Google email address is not verified.")

    email = str(claims.get("email") or "").strip().lower()
    sub = str(claims.get("sub") or "").strip()
    name = str(claims.get("name") or email.split("@")[0]).strip()[:60]
    if not email or not sub:
        raise ValueError("Google token did not include email identity.")
    return {"email": email, "sub": sub, "name": name, "email_verified": True}
