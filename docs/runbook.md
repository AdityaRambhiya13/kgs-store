# KGS (Ketan General Stores) — Production Runbook

Operational guide for deploying, securing, migrating, monitoring, and recovering the KGS FastAPI + React + Supabase platform.

---

## 1. Architecture & Hosting

| Layer | Service | Config File |
|---|---|---|
| Frontend (React 19 + Vite 7 PWA) | Vercel | [vercel.json](file:///d:/KGS/app/frontend/vercel.json) |
| Backend (FastAPI + Uvicorn + WS) | Railway (Docker, non-root `appuser`) | [Dockerfile](file:///d:/KGS/Dockerfile), [railway.toml](file:///d:/KGS/railway.toml) |
| Database & Image Storage | Supabase (PostgreSQL + `products` bucket) | [database.py](file:///d:/KGS/app/database.py) |
| CI Pipeline | GitHub Actions (`lint`, `audit`, `build`, `py_compile`, `pytest`) | [ci.yml](file:///d:/KGS/.github/workflows/ci.yml) |

---

## 2. Required Production Environment Variables

### Backend (Railway) — NEVER place these in `app/frontend/.env`
- `ENV=production`
- `ADMIN_PASSWORD` — strong random password (app **fails closed** if missing)
- `SECRET_KEY` — 64-char hex random string (`python -c "import secrets; print(secrets.token_hex(32))"`)
- `ALLOWED_ORIGINS` — exact comma-separated origins (e.g., `https://ketanstores.in,https://www.ketanstores.in`)
- `DATABASE_URL` — Supabase PostgreSQL connection string (auto-switches `:5432` → `:6543` for PgBouncer)
- `SERVICEABLE_PINCODES` — e.g., `421202,421201,421203`
- `DELIVERY_SLOTS` — e.g., `09:00-12:00,13:00-17:00,17:30-21:00`
- `FREE_DELIVERY_THRESHOLD` / `DELIVERY_FEE` — numeric strings (e.g., `1000`, `40`)
- Optional: `LOG_FORMAT=json`, `SENTRY_DSN`, `REDIS_URL`, `GEMINI_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`

### Frontend (Vercel) — Public `VITE_*` keys ONLY
- `VITE_API_URL` — Railway HTTPS backend URL
- `VITE_UPI_ID` — merchant UPI VPA
- `VITE_UPI_NAME` — display name (e.g., `Ketan General Stores`)

---

## 3. Secret Rotation Procedure (Required After Historical `app/.env` Commit)

1. Rotate **Supabase** DB password and `service_role` key; update Railway `DATABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.
2. Generate new `SECRET_KEY` and `ADMIN_PASSWORD` in Railway (all existing JWTs will cleanly expire).
3. Rotate `GEMINI_API_KEY` (if enabled) in Google Cloud Console.
4. Remove backend keys (`ADMIN_PASSWORD`, `SECRET_KEY`, `DATABASE_URL`, `RATE_LIMIT`) from local `app/frontend/.env`.
5. If repository was ever shared/public, scrub history with `git filter-repo --path app/.env --invert-paths`.

---

## 4. Database Backups & Alembic Migrations

1. **Pre-migration backup:** Always confirm Supabase daily backup / PITR is enabled AND take a manual `pg_dump` snapshot:
   ```bash
   pg_dump "$DATABASE_URL" -Fc -f kgs_backup_$(date +%Y%m%d).dump
   ```
2. **Apply Alembic migration on staging first:**
   ```bash
   cd app
   pip install -r requirements-dev.txt
   alembic upgrade head
   ```
3. **Rollback:**
   ```bash
   alembic downgrade -1
   ```
4. **Money precision upgrade (`REAL` → `NUMERIC(10, 2)`):** Uncomment step 3 in [0001_baseline_hardening.py](file:///d:/KGS/app/migrations/versions/0001_baseline_hardening.py) only during a maintenance window after staging verification.

---

## 5. Verification & Release Checklist

```bash
# Backend
python -m py_compile app/main.py app/database.py app/models.py app/jarvis.py app/websocket.py
pytest -v tests/

# Frontend
cd app/frontend
npm run lint
npm audit --omit=dev --audit-level=high
npm run build
```

Health check endpoint: `GET /health` (returns `200 {"status": "healthy", "database": "connected"}` or `503`).

---

## 6. Incident Response

- **Suspected unauthorized admin access:** Immediately rotate `ADMIN_PASSWORD` and `SECRET_KEY` in Railway, redeploy, and review `admin_audit_logs` + `jarvis_action_logs`.
- **Store outage / urgent maintenance:** Toggle maintenance mode via Admin Panel (`POST /api/admin/store-status`) to show `ShutdownPage`.
- **Oversold or stuck order:** Use Admin Panel to cancel order (`stock_qty` restores automatically when tracked) and contact customer via WhatsApp.
- **Bad deployment rollback:** Roll back in Railway (Deployments → Previous → Redeploy) and Vercel (Deployments → Promote previous).
