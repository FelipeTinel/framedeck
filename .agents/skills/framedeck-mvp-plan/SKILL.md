---
name: framedeck-mvp-plan
description: >-
  Use this skill whenever implementing features, API endpoints, database schemas,
  Alembic migrations, authentication, R2/MinIO storage, pytest suites, or React
  frontend modules for the Frame Deck MVP.
---

# Frame Deck MVP Implementation Plan

Before writing or changing code for any Frame Deck MVP feature, read the authoritative plan at [docs/implementation-plan.md](../../../docs/implementation-plan.md) for the complete 12-table PostgreSQL schema, Pydantic API contracts, `RF-01`..`RF-24` acceptance criteria, route map, traceability matrix, and sprint definitions.

## Non-Negotiable Architectural Invariants

- **Stack:**
  - Frontend: React + TypeScript + Vite + Tailwind CSS + TanStack Query.
  - Backend: FastAPI + Pydantic + SQLModel + **Alembic** (never call `create_all()` in production).
  - Database: Neon PostgreSQL (local PostgreSQL via `docker-compose.yml`).
  - Object Storage: Cloudflare R2 via **Presigned URLs** (local MinIO via `docker-compose.yml`, same S3 API).
- **No Git in MVP:** Use the immutable Content-Addressable Storage (CAS) engine keyed by SHA-256 (`objects/<sha256>`) in PostgreSQL + R2. Do not add Git or Git LFS dependencies.
- **First-Party Proxy (`/api/*`):** Keep cookies same-origin via Cloudflare Pages Function (`frontend/functions/api/[[path]].ts`) in production and Vite `/api` proxy -> `http://localhost:8000` in local dev.
- **Auth & Security:**
  - Access JWT (`HS256`, 15 min) kept **in RAM only** on the client (never `localStorage`).
  - Opaque Refresh Token (14 days) in `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth` cookie with rotation and **Reuse Detection** revoking the full `family_id`.
  - Frontend HTTP client must use **single-flight refresh** to avoid false reuse detection.
  - Argon2id password hashing, invite-only registration, bootstrap closed after first admin (`404`), admin-generated 15-min reset links (no SMTP), persistent DB lockout after 10 failed logins.
  - Enforce `require_project_member` / `require_project_owner` on every project-scoped route (IDOR protection).
- **Client-Side Media Processing (Zero Backend Compute):**
  - Chunked SHA-256 + `ag-psd` (`skipLayerImageData: true`) -> `preview.webp` via `OffscreenCanvas` inside `mediaWorker.ts`, with manual `.png` fallback when embedded composite is unavailable (test with real CMYK/16-bit `.psd` files in Sprint 1).
  - Direct browser <-> R2/MinIO uploads via Presigned URLs with `onUploadProgress` (XHR/Axios), `AbortController`, and per-file retry for batches.
  - Verify uploaded objects via `HEAD Object` before finalizing versions; only delete R2 objects when `refcount == 0`.
- **Normalized Coordinates:** Store visual comment pins `(pos_x, pos_y)` normalized between `0.0` and `1.0`.
- **Public Share Links (`/s/:token`):** Read-only previews only; never expose editable `.psd` downloads.
- **Critical `pytest` Coverage Required:** (1) Auth rotation, reuse detection revoking `family_id`, and 10-failure lockout; (2) Cross-project IDOR isolation; (3) SHA-256 deduplication and safe `refcount` cleanup on source pruning and collection/asset deletion.
- **Observability & UX Resilience:** Structured JSON logs + Sentry Free Tier; friendly Render Free cold-start UX (~50s, `"A acordar o servidor..."`).

## Explicit Non-Goals (Do Not Build in MVP)

- Git / Git LFS integration or Desktop app (Phase 2).
- OAuth social login (Google/Discord) or automated email/SMTP sending.
- Freehand drawing / redlining over images.
- Video, audio, RAW photos, native `.clip`, or native `.kra` support (only `.psd` + `.png`/`.jpg`/`.webp`).
- Soft-delete trash bin or in-app notification bell / activity feed.

## Workflow Check Before Implementing

1. Identify the target `RF-xx` items, entities, endpoints, routes, and sprint in [docs/implementation-plan.md](../../../docs/implementation-plan.md).
2. Confirm changes preserve all invariants above and stay outside the Non-Goals list.
3. Add or update the corresponding `pytest` tests and Alembic migration (if schema changes).
