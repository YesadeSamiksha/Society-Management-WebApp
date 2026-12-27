# SocietyDesk — Security Design

Preserves and extends the Phase 4.4A & 4.4B security architecture already implemented in `backend/app/core/security.py` and `backend/app/main.py`.

---

## 1. Authentication & Session Management
- **Cookie-First Session:** `POST /api/v1/auth/login` issues an HS256 JWT (`sub`, `user_id`, `society_id`, `role`, `flat_ids`, `jti`, `exp`) inside `__Host-access_token` (`HttpOnly=True`, `Secure=True` outside `development`, `SameSite=Lax`, `Path=/`, `Domain` omitted).
- **Bounded Lifetime:** `ACCESS_TOKEN_EXPIRE_MINUTES <= 120` (enforced by `Settings.validate_production_settings()`).
- **Server-Side Revocation:** `POST /api/v1/auth/logout` inserts `{jti, expires_at}` into `revoked_tokens` (TTL `expireAfterSeconds=0`) and clears the cookie. Every authenticated request checks `revoked_tokens`.
- **CSRF Protection:** `login` and `/auth/me` return an HMAC-SHA256 CSRF token bound to `jti`. Cookie-authenticated `POST`/`PUT`/`PATCH`/`DELETE` requests require matching `X-CSRF-Token` verified with `hmac.compare_digest`.
- **Proxy & Origin Defense:**
  - Vercel `proxy.ts` strips client-supplied `x-proxy-secret` and injects server-side `PROXY_SECRET`; Render rejects `/api/v1/*` requests without matching `X-Proxy-Secret` in non-development environments.
  - Exact `Origin` / `Referer` validation on mutating requests against `CORS_ORIGINS`.

## 2. Password Hashing & Startup Safeguards
- **Hashing:** `passlib` bcrypt (`hash_password` / `verify_password`). Never log plaintext passwords or secrets.
- **Dual-Lookup Transition (`admin_users` -> `users` + `roles`):** Migrate existing `admin_users` into `users` (`role = "Super Admin"`) during Phase 4.2, or support controlled fallback lookup until migration verification completes.
- **Production Startup Validation:** Rejects default `SECRET_KEY`, default `ADMIN_PASSWORD`, empty `PROXY_SECRET`, and invalid token lifetimes before serving traffic.

## 3. RBAC & Multi-Society Data Isolation
- **Permission Dependency:** Replace single `get_current_admin` with `require_permission(perm: str)` + `get_current_context() -> AuthContext(user_id, society_id, role, permissions, flat_ids)`.
- **Roles:**
  - `Super Admin`: Full society + user/role management.
  - `Treasurer`: Approve bills, credit applications/reversals, payment reversals, reports.
  - `Accountant`: Record payments, journal entries, income/expenses, BRS.
  - `Manager`: Society units, residents, complaints, facilities, assets, inventory, notices.
  - `Gate Security`: Visitors, parking view, staff attendance check-in.
  - `Resident`: Strictly scoped to `resident:portal` and `flat_id in auth.flat_ids`.
- **Tenant Isolation Rule:** `society_id` is **never** accepted as an untrusted override from request bodies for authorization; every DB query includes `{"society_id": auth.society_id, ...}`. Cross-tenant IDs return `404` or `403`.

## 4. Rate Limiting, Input Validation & Uploads
- **Login Rate Limiting:** Preserve `rate_limit_service.py` atomic MongoDB reservation (`5` attempts / `15` min window, TTL cleanup, `429` + `Retry-After`). Keep `TRUST_PROXY_HEADERS=False` unless trusted proxy chain is independently verified.
- **Input Validation:** Strict Pydantic v2 schemas, `ObjectId` validation (`400`/`404`), reject `float` on monetary fields (`Decimal` / string only), protect against mass assignment via explicit update schemas.
- **File Uploads (Excel & Documents):** Stream-enforced `4 MB` limit across all Vercel-proxied uploads (`/excel/inspect` and `/communication/documents`), `413` on oversize, extension + magic-byte/MIME validation, safe handling of malformed ZIP/XML (`400`), private S3 storage keys (`{society_id}/{module}/{uuid}_{safe_name}`) with authenticated streaming downloads wrapped in `asyncio.to_thread`—never public buckets.

## 5. Audit Logging & PII Protection
- **Immutable `audit_logs`:** Record `society_id`, `actor_user_id`, `actor_role`, `action`, `module`, `target_id`, `created_at` on all financial, credit, user-role, and export actions.
- **PII Redaction:** Never log resident names, phone numbers, emails, payment UTRs, or filesystem paths in application logs or API error responses.
