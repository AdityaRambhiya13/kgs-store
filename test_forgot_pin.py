import sys
import os

if not os.getenv("DATABASE_URL"):
    raise RuntimeError("Set DATABASE_URL environment variable before running this script.")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), 'app')))
import main
from fastapi.testclient import TestClient

client = TestClient(main.app)

response = client.post("/api/auth/forgot-pin", json={"phone": "+919999999999", "old_pin": "1234"})
print("Status Code:", response.status_code)
print("Response JSON:", response.json())
