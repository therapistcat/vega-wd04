# Mumbai Smart Civic Portal — Merge & Integration Guide (`MERGE.md`)

> **Scope:** Documentation for integrating the **Mumbai Civic Assistant** (AI-powered guidance + role-aware read-only data retrieval), database resilience fixes, Windows startup fixes, and dependency/environment updates into a new Git branch and eventually merging into `main`.  
> **Git Repository Root:** `vega-wd04/` (currently on local branch `master` at commit `2b036b9`, `8` commits ahead of `origin/main` at `bb27cee`).  
> **Application Root:** `vega-wd04/mumbai-smart-civic/`

---

## 1. Project Overview

**Mumbai Smart Civic Portal** is a full-stack civic issue reporting, prioritization, transparency, and resolution platform built for Mumbai municipal workflows across three authenticated user roles (**Citizen**, **Authority/Admin**, and **NGO**) plus **Guest** access on login/registration routes.

### Architecture Summary
* **Frontend:** React 18 + Vite 5 + React Router 6 + Axios + Leaflet (`react-leaflet`, `leaflet.heat`, `leaflet.markercluster`), using CSS custom properties in `frontend/src/index.css` for dark (`data-theme="dark"`) and light (`data-theme="light"`) themes. Vite proxies `/api/*` and `/static/*` to `http://localhost:8000`.
* **Backend:** FastAPI + Uvicorn + Motor/PyMongo (MongoDB Atlas) + JWT authentication (`python-jose`, `passlib/bcrypt`) + YOLOv8 (`ultralytics`) image detection + SHA-256 blockchain audit ledger + Emergency Visual Guide (Gemini + ReportLab) + AI Civic Assistance Chatbot (Groq via `httpx`).
* **Auxiliary Service:** `whatsapp-bridge/` contains an Express placeholder (`node index.js` on port `3000`); Baileys transport is disabled and Whapi webhooks call FastAPI directly.

---

## 2. Current Project Structure

```text
vega-wd04/
├── .git/
└── mumbai-smart-civic/
    ├── .gitignore                             # Updated to ignore .env files
    ├── CHANGES_NGO.md
    ├── MERGE.md                               # This integration & merge guide
    ├── README.md
    ├── conflicts.txt
    ├── docker-compose.yml
    ├── backend/
    │   ├── .env                               # Local secrets (DO NOT COMMIT; currently tracked in HEAD!)
    │   ├── .env.example                       # Added: placeholder-only env template
    │   ├── requirements.txt
    │   ├── app/
    │   │   ├── main.py                        # Modified: torch preload + chatbot router mount
    │   │   ├── ai/                            # Existing OpenAI-compatible tool-calling agent
    │   │   ├── api/v1/                        # admin, auth, blockchain, citizen, clusters, detection,
    │   │   │                                  # issues, moderation, ngo, ngo_requests, traffic, vapi, whatsapp
    │   │   ├── blockchain/                    # SHA-256 audit chain & verification
    │   │   ├── chatbot/                       # Added: Mumbai Civic Assistant (Groq + RBAC data retrieval)
    │   │   │   ├── __init__.py
    │   │   │   ├── router.py                  # POST /api/v1/chatbot/message
    │   │   │   ├── service.py                 # Groq API client, prompt builder, route allowlist filtering
    │   │   │   └── data_service.py            # Role-aware read-only MongoDB query & privacy layer
    │   │   ├── core/
    │   │   │   ├── config.py                  # Modified: Groq settings
    │   │   │   ├── database.py                # Modified: Atlas timeout + public DNS SRV fallback
    │   │   │   └── security.py                # Modified: get_optional_current_user
    │   │   ├── emergency/                     # Gemini + ReportLab emergency visual PDF generator
    │   │   ├── ml_models/                     # best.pt YOLO weights
    │   │   ├── models/                        # complaint_model, ngo_request_model, user_model
    │   │   ├── schemas/                       # Pydantic schemas
    │   │   ├── services/                      # detection, duplicate, geo, impact_engine, spatial, etc.
    │   │   └── static/                        # uploads/ and generated/
    │   ├── ml_engine/
    │   └── scripts/
    ├── frontend/
    │   ├── package.json
    │   ├── package-lock.json                  # Modified: synced during npm install
    │   ├── vite.config.js
    │   ├── dist/                              # Rebuilt production bundle (previously tracked in HEAD)
    │   └── src/
    │       ├── App.jsx                        # Modified: mounts <CivicChatbot /> inside <BrowserRouter>
    │       ├── index.css                      # Modified: .toast bottom offset + .civic-chatbot-* styles
    │       ├── components/
    │       │   ├── AppLayout.jsx
    │       │   ├── CivicChatbot.jsx           # Added: floating launcher, chat UI, structured data cards
    │       │   ├── Navbar.jsx
    │       │   ├── Sidebar.jsx
    │       │   └── ui/                        # Button, Card, InputField, ThemeToggle, etc.
    │       ├── context/NGOContext.jsx
    │       ├── pages/
    │       │   ├── AuthContainer.jsx / Login.jsx / Register.jsx
    │       │   ├── citizen/                   # Dashboard, MyComplaints, ProgressDashboard, Heatmap,
    │       │   │                              # BlockchainLedger, Notifications, EmergencyAssistant, ClusterPage
    │       │   ├── admin/                     # Dashboard, AllComplaints, ResolveComplaint, Analytics,
    │       │   │                              # NGORequests, BlockchainLedger, TrafficPrediction, BlockedUsers
    │       │   ├── ngo/                       # Dashboard, AvailableIssues, MyAssistanceRequests, AssignedIssues
    │       │   └── shared/NearbyIssues.jsx
    │       └── utils/
    │           ├── api.js
    │           └── chatbotApi.js              # Added: /chatbot/message API helper & role route filter
    └── whatsapp-bridge/
```

---

## 3. Summary of Recent Changes

### A. AI-Powered Civic Assistance Chatbot (**Mumbai Civic Assistant**)
* **Conversational Guidance & Context-Aware Navigation:** Integrated a single role-aware assistant (`Mumbai Civic Assistant` — *Your Civic Assistance Guide*) backed by Groq (`POST /api/v1/chatbot/message`) that explains Citizen, Authority/Admin, and NGO workflows, answers civic awareness questions, retains recent conversation context, and surfaces clickable navigation links strictly filtered to routes permitted for the user's role.
* **Role-Aware Read-Only Live Data Retrieval:** Extended the assistant to retrieve verified, read-only MongoDB data for authenticated users without letting the LLM touch the database:
  * **Citizen:** Views own complaints (`user_id` match), filters by status/category/ward, summarizes personal complaint history, and inspects details of own complaints (including ordinal follow-ups such as *"first one"*). Blocked from viewing other users' complaint details.
  * **Authority/Admin:** Views portal-wide complaint statistics, category/status/ward filters, recent complaints, impact-enriched complaint details, and recurring issue trends (subject to `_effective_authority_level >= authority_min_level_list`).
  * **NGO:** Views open unassigned available issues, own assigned issues, own assistance requests, community-level statistics/recurring patterns over permitted issues, and details only for unassigned open issues or issues assigned to that NGO—with reporter PII stripped.
  * **Guest:** Receives general portal guidance and login/registration navigation only; denied live complaint/stat retrieval.
* **Native Glassmorphism & Theme Support:** Built as a fixed bottom-right launcher (`FiMessageCircle`) and compact chat panel using existing CSS variables (`--bg-surface`, `--bg-base`, `--bg-input`, `--text-primary`, `--border-default`, `--primary`, `--info`, `--warning`, `--success`, `--danger`), automatically adapting to dark/light mode switches, mobile viewports, and structured KPI/complaint cards.

### B. Reliability, Environment & Runtime Fixes
* **Windows PyTorch / YOLO Startup Fix (`backend/app/main.py`):** Preloaded `torch` prior to router imports to avoid Windows `OSError: [WinError 1114] ... c10.dll` when `numpy`/`cv2` load first.
* **MongoDB Atlas Resilience (`backend/app/core/database.py`):** Raised `serverSelectionTimeoutMS` and `connectTimeoutMS` to `15000` ms and added an automatic public DNS SRV fallback (`8.8.8.8`, `1.1.1.1`) when local router DNS times out on `mongodb+srv://`.
* **Dependencies & Env Hygiene:** Synced missing frontend dependencies (`leaflet.markercluster`, `ogl`), installed missing Python packages (`albumentations==1.4.24`, `google-generativeai==0.8.6`), added `.env` rules to `.gitignore`, and created `backend/.env.example`.

---

## 4. Files Added, Modified and Deleted

### Added Files (Uncommitted in Working Tree)
| File | Purpose |
| :--- | :--- |
| `mumbai-smart-civic/backend/.env.example` | Placeholder-only environment template including `GROQ_API_KEY` and `GROQ_MODEL`. |
| `mumbai-smart-civic/backend/app/chatbot/__init__.py` | Exposes `chatbot` FastAPI router. |
| `mumbai-smart-civic/backend/app/chatbot/router.py` | Defines `POST /api/v1/chatbot/message` and request/response schemas. |
| `mumbai-smart-civic/backend/app/chatbot/service.py` | Groq API integration, role-aware prompt, JSON parsing, rate-limit/error handling, RBAC link filtering. |
| `mumbai-smart-civic/backend/app/chatbot/data_service.py` | Read-only MongoDB query/aggregation layer with strict per-role ownership & privacy checks. |
| `mumbai-smart-civic/frontend/src/utils/chatbotApi.js` | Axios wrapper for `/chatbot/message`, friendly error normalization, client-side role route filter. |
| `mumbai-smart-civic/frontend/src/components/CivicChatbot.jsx` | Floating launcher, chat dialog, suggestions, structured KPI/complaint cards, retry & clear controls. |
| `mumbai-smart-civic/MERGE.md` | This merge and integration guide. |

### Modified Source & Config Files (Uncommitted vs `HEAD` `master`)
| File | Summary of Changes |
| :--- | :--- |
| `mumbai-smart-civic/.gitignore` | Added `.env`, `**/.env`, `!.env.example`, `!**/.env.example`. |
| `mumbai-smart-civic/backend/app/core/config.py` | Added `groq_api_key`, `groq_model`, `groq_api_base`, `groq_timeout_seconds`. |
| `mumbai-smart-civic/backend/app/core/database.py` | Increased Mongo timeouts to `15000` ms and added `_enable_public_dns_fallback()` for SRV timeouts. |
| `mumbai-smart-civic/backend/app/core/security.py` | Added `optional_oauth2_scheme` and `get_optional_current_user` (with DB-unavailable JWT fallback). |
| `mumbai-smart-civic/backend/app/main.py` | Added safe `torch` preload before router imports and mounted `chatbot_router` under `/api/v1`. |
| `mumbai-smart-civic/frontend/src/App.jsx` | Imported and rendered `<CivicChatbot />` inside `<BrowserRouter>`. |
| `mumbai-smart-civic/frontend/src/index.css` | Shifted `.toast` to `bottom: 88px` (mobile `82px`) and appended `.civic-chatbot-*` styles. |
| `mumbai-smart-civic/frontend/package-lock.json` | Updated by `npm install` when installing missing `leaflet.markercluster` and `ogl` packages. |

### Generated / Local Files (Do NOT Commit Directly)
* `mumbai-smart-civic/backend/.env` — **WARNING:** Already tracked in `HEAD` and modified locally with real credentials (`GROQ_API_KEY`, `GROQ_MODEL`, etc.). Must be untracked (`git rm --cached`) before pushing.
* `mumbai-smart-civic/frontend/dist/` (`index.html` modified, hashed `.js`/`.css` assets deleted/regenerated) — Generated by `vite build`.
* `mumbai-smart-civic/frontend/node_modules/.vite/deps/` — Tracked Vite pre-bundle cache modified by `vite` dev server.
* `mumbai-smart-civic/backend/**/__pycache__/*.cpython-311.pyc` — Python bytecode artifacts.

### Branch Divergence Note (`master` vs `origin/main`)
In addition to the uncommitted chatbot changes above, local branch `master` (`2b036b9`) is **8 commits ahead of `origin/main` (`bb27cee`)**, containing prior team work across `admin.py`, `blockchain.py`, `citizen.py`, `issues.py`, `ngo.py`, `ngo_requests.py`, `vapi.py`, `whatsapp.py`, `complaint_model.py`, `ngo_request_model.py`, `complaint_schema.py`, `ngo_request_schema.py`, `emergency/*`, `services/*`, and frontend pages (`App.jsx`, `Navbar.jsx`, `Sidebar.jsx`, `NGOContext.jsx`, `index.css`, Citizen/Admin/NGO/NearbyIssues pages).

---

## 5. Backend Changes

1. **Configuration (`backend/app/core/config.py`):**
   * Added `groq_api_key: str | None = None`, `groq_model: str = "llama-3.3-70b-versatile"`, `groq_api_base: str = "https://api.groq.com/openai/v1"`, and `groq_timeout_seconds: float = 25.0`.
2. **Optional Authentication (`backend/app/core/security.py`):**
   * Added `optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)` and `get_optional_current_user()`.
   * Returns `None` when unauthenticated, invalid, expired, or blocked (`is_blocked`), allowing guest access without triggering `401`. If MongoDB is momentarily unreachable after JWT signature verification, falls back to the signed JWT's `role` claim (`{"id": subject, "role": token_role}`) for guidance safety.
3. **Chatbot Module (`backend/app/chatbot/`):**
   * `router.py`: Exposes `POST /api/v1/chatbot/message`, validates non-empty messages (`1..1000` chars), caps history (`<= 20` items) and `context_complaint_ids` (`<= 10`), and returns `ChatbotMessageResponse` (`reply`, `role_context`, `navigation_links`, optional `data`).
   * `data_service.py`: Deterministic intent/filter extraction (`detail`, `trends`, `stats`, `list`, plus ordinal follow-up resolution) and strictly read-only MongoDB queries scoped per role. Uses `enrich_complaints_with_impact` for Authority/Admin views.
   * `service.py`: Combines role context, `ROUTE_CATALOG` allowlist, and verified `retrieved_data` (when applicable) into a concise prompt for Groq (`httpx.AsyncClient`). Handles `response_format` fallback, single retry on `429` with `retry-after <= 4s`, and clean `429`/`502`/`503`/`504` error responses without leaking keys or stack traces.
4. **Startup & DB (`backend/app/main.py`, `backend/app/core/database.py`):**
   * `main.py`: Preloads `torch` in a `try/except` block before router imports; mounts `chatbot_router` with `prefix=settings.api_v1_prefix`.
   * `database.py`: Uses `15000` ms selection/connect timeouts and retries with `dnspython` public nameservers (`8.8.8.8`, `1.1.1.1`) on `ConfigurationError` or `ServerSelectionTimeoutError` for `mongodb+srv://`.

---

## 6. Frontend Changes

1. **API Layer (`frontend/src/utils/chatbotApi.js`):**
   * Calls `api.post('/chatbot/message', ...)` with a `28000` ms timeout via the existing Axios instance (`frontend/src/utils/api.js`), keeping API logic separate from UI components.
   * Reads `localStorage` (`token`, `user`) via `getAuthSnapshot()` to identify `roleContext` (`guest`, `citizen`, `authority`, `ngo`) and `identityKey` for session isolation.
   * Filters returned `navigation_links` client-side against `ALLOWED_PATHS_BY_ROLE` as defense-in-depth.
   * Translates offline/timeout/`400`/`422`/`429`/`5xx` failures into friendly messages.
2. **UI Component (`frontend/src/components/CivicChatbot.jsx`):**
   * Renders a minimal bottom-right circular toggle button (`FiMessageCircle` / `MdClose`, zero neon/glow/robot graphics).
   * Header displays `"Mumbai Civic Assistant"`, `"Your Civic Assistance Guide"`, clear conversation button (`MdDeleteOutline`), and close button (`MdClose`).
   * Displays the exact welcome message, role-tailored clickable suggestion chips, left/right aligned message bubbles, structured KPI & complaint cards (`renderDataCards`), `"View details"` drill-down button, clickable navigation buttons (`navigate(link.path)`), animated `"Thinking"` indicator, error banner with `"Retry"`, and multiline `<textarea>` (`"Ask a question"` placeholder, `Enter` to send, `Shift+Enter` for newline, auto-scroll, `sessionStorage` persistence across open/close and page navigation, auto-reset on account/role switch).
3. **Routing & Styling (`frontend/src/App.jsx`, `frontend/src/index.css`):**
   * Mounted `<CivicChatbot />` once inside `<BrowserRouter>` in `App.jsx` so it appears across public, Citizen, NGO, Admin, and shared pages while remaining fixed on scroll.
   * Appended `.civic-chatbot-*` rules to `index.css` using semantic theme variables (`--bg-surface`, `--bg-base`, `--bg-input`, `--text-primary`, `--text-secondary`, `--text-muted`, `--border-default`, `--primary`, `--primary-subtle`, `--info`/`--info-bg`, `--warning`/`--warning-bg`, `--success`/`--success-bg`, `--danger`/`--danger-bg`) and adjusted `.toast` `bottom` spacing so toasts do not collide with the launcher.

---

## 7. Authentication and Role-Based Changes

* **No breaking auth changes:** Existing login (`POST /api/v1/auth/login`, `POST /api/v1/auth/mock-ngo-login`), registration (`POST /api/v1/auth/register`, `POST /api/v1/auth/register/authority`), `get_current_user`, `require_roles`, `require_ngo`, and `require_authority` remain untouched.
* **Additive optional auth:** Only `get_optional_current_user` was added in `security.py` exclusively for `POST /api/v1/chatbot/message`.
* **Double-enforced RBAC for chatbot navigation & data:**
  * Backend resolves `role_context` exclusively from the verified JWT (never from client payload) and filters both MongoDB queries (`data_service.py`) and `navigation_links` (`service.py`).
  * Frontend filters `navigation_links` again in `chatbotApi.js` (`ALLOWED_PATHS_BY_ROLE`) before rendering.
  * **Citizen** cannot access `/admin/*`, `/ngo/*`, or other citizens' complaint details via chatbot.
  * **NGO** cannot access `/admin/*`, `/citizen/*`, reporter PII, or non-open/non-assigned complaint details via chatbot.
  * **Guest** receives `/` and `/register` links only and zero database records.

---

## 8. Database and API Changes

* **Database Schema / Collections:** **None.** Zero new collections, indexes, or schema migrations were added. All queries read from existing `complaints` and `ngo_requests` collections via `COMPLAINTS_COLLECTION`, `NGO_REQUESTS_COLLECTION`, and `serialize_complaint`.
* **New Backend Endpoint:**
  * `POST /api/v1/chatbot/message`
    * **Auth:** Optional Bearer JWT (`get_optional_current_user`).
    * **Request JSON:** `{ message, history, current_path, context_complaint_ids }`.
    * **Response JSON:** `{ reply, role_context, navigation_links, data }`, where `data` is `null` for guidance queries or `{ kind, title, empty_message, stats, complaints, total_matching }` for live data queries.
* **Existing Endpoints:** All existing `/api/v1/auth/*`, `/api/v1/c/*`, `/api/v1/a/*`, `/api/v1/ngo/*`, `/api/v1/ngo-requests/*`, `/api/v1/blockchain/*`, `/api/v1/detection/*`, `/api/v1/issues/*`, `/api/v1/moderation/*`, `/api/v1/traffic/*`, `/api/v1/vapi/*`, `/api/v1/whatsapp/*`, `/api/v1/ai/*`, `/api/v1/clusters/*`, `/api/emergency-visual`, and `/health` routes are unchanged.

---

## 9. Environment Variables and Dependencies

### Environment Variables (`backend/.env` / `backend/.env.example`)
* **New / Chatbot-specific:**
  * `GROQ_API_KEY=<your-groq-api-key>` (required for AI responses; never expose in frontend code)
  * `GROQ_MODEL=<model-id>` (defaults to `llama-3.3-70b-versatile` in `config.py`; set to an available Groq model on your account such as `qwen/qwen3.8-27b` if `llama-3.3-70b-versatile` is unavailable)
* **Existing Core & Optional Variables (use placeholders in docs/templates):**
  * `MONGODB_URL`, `MONGODB_DB_NAME`, `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`
  * `AUTHORITY_CODE_INSPECTOR`, `AUTHORITY_CODE_WARD_OFFICER`, `AUTHORITY_CODE_DEPUTY_COMMISSIONER`, `AUTHORITY_CODE_COMMISSIONER`, `AUTHORITY_MIN_LEVEL_*`
  * `SEED_AUTHORITY_*`, `SEED_CITIZEN_*`
  * `MODEL_PATH`, `DETECTION_*`, `ML_SERVICE_*`, `DUPLICATE_*`, `CLUSTER_*`
  * `OPENAI_API_KEY`, `OPENAI_API_BASE`, `AI_AGENT_*`, `GEMINI_API_KEY`, `VAPI_SERVICE_TOKEN`, `WHATSAPP_*`

> **CRITICAL SECURITY NOTE:** `mumbai-smart-civic/backend/.env` is currently **tracked in Git (`HEAD`)**. Adding `.env` to `.gitignore` only ignores *untracked* files—Git will still stage and commit `backend/.env` unless you untrack it first (`git rm --cached mumbai-smart-civic/backend/.env`) before committing to your feature branch. Never commit `.env` with real credentials.

### Dependencies
* **Backend (`backend/requirements.txt`):** Uses `httpx==0.28.1` (already present in `requirements.txt`) for Groq HTTP requests and `dnspython` (installed via `pymongo`) for SRV fallback. No new packages were added to `requirements.txt`. *(Note: during local setup, `albumentations==1.4.24` from `requirements.txt` and `google-generativeai` required by `app/emergency/gemini_service.py` were also installed in the Python 3.11 environment.)*
* **Frontend (`frontend/package.json` / `frontend/package-lock.json`):** Uses existing `react`, `react-router-dom`, `axios`, and `react-icons` (`FiMessageCircle`, `Md*`). No new packages were added to `package.json`; `npm install` restored `leaflet.markercluster` and `ogl` in `node_modules`.

---

## 10. Potential Merge Conflicts

### A. Uncommitted Chatbot Changes vs Future `main` / Team Changes
1. **`mumbai-smart-civic/backend/app/main.py`** *(High likelihood — already listed in `conflicts.txt`)*
   * **What changed:** Added `torch` preload at lines 4–8, `from app.chatbot.router import router as chatbot_router`, and `app.include_router(chatbot_router, prefix=settings.api_v1_prefix)`.
   * **Why conflict may occur:** Any PR adding/reordering routers, CORS origins, or lifespan logic touches lines 10–82.
   * **Must preserve:** Both existing routers/middleware/lifespan AND the `torch` preload + `chatbot_router` mount.
2. **`mumbai-smart-civic/frontend/src/App.jsx`** *(High likelihood — already listed in `conflicts.txt`)*
   * **What changed:** Imported `CivicChatbot` and rendered `<CivicChatbot />` inside `<BrowserRouter>` after `<Routes>`.
   * **Why conflict may occur:** Any new route or provider wrapper added in `main` touches `App.jsx`.
   * **Must preserve:** All `<Route>` definitions, `ProtectedRoute`/`AuthenticatedRoute` guards, `<NGOProvider>`, and `<CivicChatbot />` remaining inside `<BrowserRouter>` (so `useNavigate`/`useLocation` work).
3. **`mumbai-smart-civic/frontend/src/index.css`** *(High likelihood)*
   * **What changed:** Appended `.toast { bottom: 88px; }` and `.civic-chatbot-*` classes at the end of the file (`~611` lines).
   * **Why conflict may occur:** Almost every frontend styling change appends to the end of `index.css`.
   * **Must preserve:** Keep both `main`'s new CSS rules and the `.civic-chatbot-*` block + `.toast` bottom adjustment. Check that no duplicate `.toast` overrides break mobile spacing.
4. **`mumbai-smart-civic/backend/app/core/config.py`** *(Medium likelihood)*
   * **What changed:** Added `groq_api_key`, `groq_model`, `groq_api_base`, `groq_timeout_seconds` to `Settings`.
   * **Why conflict may occur:** Adding new environment variables to `Settings` touches the same class block.
   * **Must preserve:** All existing settings and all four `groq_*` fields.
5. **`mumbai-smart-civic/backend/app/core/security.py`** *(Medium likelihood)*
   * **What changed:** Added `optional_oauth2_scheme` and `get_optional_current_user`.
   * **Why conflict may occur:** Updates to JWT validation, blocking checks, or authority rank helpers touch adjacent lines.
   * **Must preserve:** Existing `get_current_user`, `require_roles`, `require_ngo`, `require_authority`, and `get_optional_current_user` (ensure `is_blocked` check stays consistent if blocking logic changes).
6. **`mumbai-smart-civic/backend/app/core/database.py`** *(Low–Medium likelihood)*
   * **What changed:** Updated `connect_to_mongo()` timeout and DNS fallback (`_enable_public_dns_fallback`, `_attempt_connect`).
   * **Why conflict may occur:** Adding new MongoDB indexes in `init_indexes()` or changing client options.
   * **Must preserve:** All indexes in `init_indexes()` and the resilient `connect_to_mongo()` retry logic.
7. **`mumbai-smart-civic/.gitignore`** *(Low–Medium likelihood)*
   * **What changed:** Added `.env` and `**/.env` ignore patterns (`!.env.example`).
   * **Special attention:** Also verify `backend/.env` is removed from Git tracking before merging.
8. **Build/Cache Artifacts (`frontend/dist/`, `frontend/node_modules/.vite/deps/`, `frontend/package-lock.json`, `backend/**/__pycache__/`)** *(Very high noise risk — `node_modules/.vite/deps/_metadata.json` is in `conflicts.txt`)*
   * **Special attention:** Do **not** manually merge hashed `dist/assets/*` or `.vite/deps/*` files. Either exclude them from the feature branch commit or regenerate them via `npm run build` after merging source files.

### B. Possible Cross-Branch Conflicts (`master` vs `origin/main` — 8 commits ahead)
Because local `master` is currently `8` commits ahead of `origin/main` (`bb27cee`), merging `master` (plus the chatbot work) into `origin/main` can also touch files that changed between `bb27cee` and `2b036b9` if `origin/main` received parallel commits:
* Backend: `admin.py`, `blockchain.py`, `citizen.py`, `issues.py` (new), `ngo.py` (new), `ngo_requests.py`, `vapi.py`, `whatsapp.py` (new), `complaint_model.py`, `ngo_request_model.py`, `complaint_schema.py`, `ngo_request_schema.py`, `emergency/*`, `services/*`.
* Frontend: `Navbar.jsx`, `Sidebar.jsx`, `ReportDetailsModal.jsx`, `NGOContext.jsx`, `pages/citizen/{Dashboard,Heatmap,MyComplaints}.jsx`, `pages/admin/{Dashboard,AllComplaints,BlockchainLedger}.jsx`, `pages/ngo/{Dashboard,AssignedIssues}.jsx`, `pages/shared/NearbyIssues.jsx`.
* **Pay special attention** to `complaint_schema.py` and `Sidebar.jsx` (both listed in `conflicts.txt`) to ensure route paths match `ROUTE_CATALOG` in `backend/app/chatbot/service.py` and `ALLOWED_PATHS_BY_ROLE` in `frontend/src/utils/chatbotApi.js`.

---

## 11. Existing Functionality to Preserve

After resolving any merge conflicts, verify none of the following behaviors are altered or regressed:

1. **Citizen Authentication:** `POST /api/v1/auth/register` and `POST /api/v1/auth/login` (`login_as="citizen"`), JWT issuance, blocked-user `403` enforcement, and `GET /api/v1/auth/me`.
2. **Authority/Admin Authentication:** `POST /api/v1/auth/register/authority` and `POST /api/v1/auth/login` (`login_as="authority"`) with rank-specific `authority_code` validation (`MUM-INS-1101`, `MUM-WARD-2202`, `MUM-DEP-3303`, `MUM-COM-4404`) and `require_authority(min_level)` ACLs.
3. **NGO Authentication:** `POST /api/v1/auth/login` (`login_as="ngo"`) and `POST /api/v1/auth/mock-ngo-login`, plus `require_ngo()` guard.
4. **Citizen Dashboard (`/citizen/dashboard`) & Complaint Registration:** Quick Complaint / My Complaints submission (`Title`, `Category`, `Description`, `Ward`, `Nearest Landmark`, optional `Lat/Lng`, mandatory `Image Evidence`), YOLO `/detect` check, `DETECTION_STRICT_MODE` validation, duplicate clustering, community feed upvotes, area search, hotline display (`+16018043496`), and daily priority card.
5. **Complaint Tracking:** `/citizen/my-complaints`, `/citizen/progress-dashboard`, `/citizen/heatmap`, `/issues/nearby`, `/citizen/blockchain-ledger`, and `/citizen/notifications`.
6. **Admin Dashboard (`/admin/*`):** Ranked priority queue (`impact_score`), Top Recommended Actions, `/admin/all-complaints` filtering, `/admin/resolve` mandatory fixed-work image on `Resolved`, `/admin/analytics` spatial heatmap, `/admin/ngo-requests` approval/rejection, `/admin/blockchain-ledger`, `/admin/traffic-prediction`, and `/admin/blocked`.
7. **NGO Dashboard (`/ngo/*`):** `/ngo/dashboard` stats, `/ngo/available-issues` request flow, `/ngo/my-requests`, and `/ngo/assigned-issues` progress updates (`Pending` / `In Progress` / `Resolved` synced to `complaints`).
8. **Existing Database Operations & Integrations:** All MongoDB indexes in `init_indexes()`, blockchain ledger anchoring/verification, Emergency Visual Assistant (`/api/emergency-visual` PDF generation), Vapi webhook, WhatsApp webhook, and existing `/api/v1/ai/query` endpoint.
9. **Frontend Navigation & Dark/Light Theme:** `Sidebar.jsx`, `Navbar.jsx`, `ProtectedRoute`/`AuthenticatedRoute`, `ThemeToggle.jsx` (`data-theme='dark'|'light'`), and `localStorage` theme persistence.

---

## 12. Recommended Future Merge Strategy

> **Do not run these commands until you are ready to push and integrate.**

1. **Fetch latest remote state without modifying `main`:**
   ```powershell
   cd D:\arnold\vega-wd04
   git fetch origin
   ```
2. **Create a new feature branch from your current base (`master`):**
   ```powershell
   git checkout -b feat/civic-assistant-chatbot
   ```
3. **Untrack `backend/.env` BEFORE staging anything (critical for secret safety):**
   ```powershell
   git rm --cached mumbai-smart-civic/backend/.env
   ```
   *(Verify `mumbai-smart-civic/backend/.env` remains on disk locally and now shows as ignored rather than staged/modified.)*
4. **Stage only intended source, config, and documentation files (avoid committing `__pycache__`, `.vite/deps`, or stray local test artifacts):**
   ```powershell
   git add mumbai-smart-civic/.gitignore
   git add mumbai-smart-civic/MERGE.md
   git add mumbai-smart-civic/backend/.env.example
   git add mumbai-smart-civic/backend/app/chatbot/
   git add mumbai-smart-civic/backend/app/core/config.py mumbai-smart-civic/backend/app/core/database.py mumbai-smart-civic/backend/app/core/security.py mumbai-smart-civic/backend/app/main.py
   git add mumbai-smart-civic/frontend/src/App.jsx mumbai-smart-civic/frontend/src/index.css mumbai-smart-civic/frontend/src/components/CivicChatbot.jsx mumbai-smart-civic/frontend/src/utils/chatbotApi.js
   git add mumbai-smart-civic/frontend/package-lock.json
   ```
   *(Review `git status` and `git diff --cached` to confirm no secrets, `.pyc`, or `.vite` files are staged.)*
5. **Commit on the feature branch and compare with `origin/main`:**
   ```powershell
   git commit -m "Add role-aware AI Mumbai Civic Assistant chatbot and DB resilience fixes"
   git log --oneline origin/main..HEAD
   git diff --stat origin/main...HEAD
   ```
6. **Sync the feature branch with the latest `origin/main`:**
   ```powershell
   git merge origin/main
   ```
   * If conflicts occur in `main.py`, `App.jsx`, `index.css`, `config.py`, `security.py`, `database.py`, or `.gitignore`, resolve carefully keeping **both** `origin/main` updates and the chatbot additions (never accept an incoming `.env` overwrite).
   * If `frontend/dist/` or `frontend/node_modules/.vite/deps/` conflict, resolve by rebuilding (`npm run build` in `mumbai-smart-civic/frontend`) or keeping `origin/main`'s state if `dist/` is not meant to be committed.
7. **Run the Post-Merge Testing Checklist (Section 13) locally on the merged feature branch.**
8. **Push the feature branch and open a Pull Request into `main`:**
   ```powershell
   git push -u origin feat/civic-assistant-chatbot
   ```
   * Open a PR targeting `main`, attach test results, confirm CI/review checks pass, and **merge only after full verification**.

---

## 13. Post-Merge Testing Checklist

### Commands to Start & Build Locally
* **Backend startup** (from `mumbai-smart-civic/backend`):
  ```powershell
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
  ```
* **Frontend build check** (from `mumbai-smart-civic/frontend`):
  ```powershell
  npm install
  npm run build
  ```
* **Frontend dev server** (from `mumbai-smart-civic/frontend`):
  ```powershell
  npm run dev
  ```

### Functional Verification
- [ ] **Backend Health & Startup:** `GET http://127.0.0.1:8000/health` returns `{"status":"ok","database_connected":true,"database_error":null}` and YOLO loads with no `c10.dll` error.
- [ ] **Frontend Build & Load:** `npm run build` exits `0`; `http://localhost:5173/` loads with zero console errors.
- [ ] **Authentication (All 3 Roles):** Citizen login, Authority login (with rank code), and NGO login (`mock-ngo-login` / NGO credentials) succeed and route to their respective dashboards.
- [ ] **Complaint Registration:** Citizen submits a complaint on `/citizen/dashboard` or `/citizen/my-complaints` with Title, Category, Description, Ward, Nearest Landmark, and mandatory Image Evidence; `/detect` runs and complaint persists in MongoDB.
- [ ] **Complaint Tracking & Dashboards:** Citizen (`/citizen/my-complaints`, `/citizen/progress-dashboard`, `/citizen/heatmap`), Authority (`/admin/dashboard`, `/admin/all-complaints`, `/admin/resolve`, `/admin/analytics`, `/admin/ngo-requests`), and NGO (`/ngo/dashboard`, `/ngo/available-issues`, `/ngo/my-requests`, `/ngo/assigned-issues`) all function normally.
- [ ] **Chatbot UI & Core Flow:** Floating bottom-right icon appears across pages, opens/closes cleanly, displays welcome message and role-relevant suggestion chips, sends messages on `Enter` (`Shift+Enter` inserts newline), auto-scrolls, shows loading indicator, and clears conversation cleanly.
- [ ] **Groq Integration & Error Handling:** `POST /api/v1/chatbot/message` returns valid responses using `GROQ_API_KEY` and `GROQ_MODEL`; empty messages return `422`; simulated network/API failures show user-friendly error + **Retry** button without exposing keys or stack traces.
- [ ] **Role-Aware Guidance & Navigation RBAC:**
  - Guest gets general guidance and only `/` or `/register` links (never `/admin/*` or `/ngo/*`).
  - Citizen gets Citizen links (`/citizen/*`) and never `/admin/*`.
  - Authority/Admin gets `/admin/*` links (e.g., `/admin/analytics`, `/admin/resolve`).
  - NGO gets `/ngo/*` links.
  - Unrelated prompts are politely declined back to Mumbai civic topics.
- [ ] **Role-Aware Live Data Retrieval (Read-Only):**
  - Guest live-data queries are denied (`0` records exposed).
  - Citizen retrieves own complaints, counts, status filters, ordinal follow-up details, and is blocked from viewing another user's complaint ID.
  - Authority/Admin retrieves overall stats, category/status filters, recent complaints, details, and recurring trends.
  - NGO retrieves unassigned open issues, own assigned issues, permitted community stats, and is blocked from viewing unauthorized non-open/non-assigned complaint details (with zero reporter PII exposed).
- [ ] **Dark & Light Themes + Mobile:** Toggle `ThemeToggle` on both Auth pages and Dashboard layout; verify contrast on launcher, window, bubbles, KPI cards, complaint cards, input field, and mobile viewport (`<= 768px`).

---

## 14. Recovery and Rollback Guidance

* **Abort an in-progress merge conflict:**
  ```powershell
  git merge --abort
  ```
* **Revert a problematic merge commit after merging into `main` (safe for shared history):**
  ```powershell
  git checkout main
  git revert -m 1 <merge-commit-sha>
  git push origin main
  ```
* **Disable or roll back only the Chatbot feature without disturbing existing portal functionality:**
  1. Remove `<CivicChatbot />` from `mumbai-smart-civic/frontend/src/App.jsx` and revert the `.toast` / `.civic-chatbot-*` block in `index.css`.
  2. Remove `app.include_router(chatbot_router, ...)` from `mumbai-smart-civic/backend/app/main.py`.
  3. Because no database collections or existing auth/complaint workflows were altered, the rest of the portal continues operating immediately with zero data migration needed.
