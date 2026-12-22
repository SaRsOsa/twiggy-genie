# Twiggy Genie — Architecture

Twiggy Genie separates conversational AI from commerce authority. The LLM orchestrates tool calls over the real remote **MCP Streamable HTTP** endpoint (`/mcp`), while every safety rule, price calculation, confirmation lock, and injection boundary is enforced deterministically in Python and Postgres.

## System Overview

```mermaid
flowchart LR
    UI["Genie Web UI<br/>(Next.js + Tailwind on Vercel)"]
    Ext["External MCP Clients<br/>(Claude Desktop, Cursor, Inspector)"]
    API["FastAPI Backend (Render)<br/>REST + SSE (/api/chat/stream)"]
    Agent["Genie Agent<br/>(Gemini + Turn Confirmation Gate)"]
    MCP["Remote MCP Server (/mcp)<br/>Streamable HTTP · Stateless · JWT Auth<br/>Exactly 8 Tools"]
    Svc["Shared Commerce & Guardrails<br/>(backend/commerce + backend/guardrails)"]
    DB[("Neon Postgres<br/>(psycopg3 · PgBouncer-safe)")]

    UI -- "HTTPS + Bearer JWT<br/>SSE Events" --> API
    API --> Agent
    Agent -- "MCP Streamable HTTP<br/>(Bearer JWT)" --> MCP
    Ext -- "MCP Streamable HTTP<br/>(Bearer JWT)" --> MCP
    API -- "Read-only UI routes &<br/>Group Orders REST" --> Svc
    MCP --> Svc
    Svc --> DB
```

### Runtime & Deployment Choices
- **Single-service ASGI mount (`backend/api/main.py`):** `/mcp` and `/mcp/` are mounted directly as Starlette ASGI `Route`s wrapped in `BearerAuthASGIMiddleware`, preventing 307 redirects on `/mcp`.
- **Stateless MCP (`stateless_http=True`):** Cold starts and horizontal restarts on Render never drop client sessions. Identity is bound per request via `contextvars` from the verified Bearer JWT.
- **Neon Postgres pooler safety (`backend/db/schema.py`):** Connections use `prepare_threshold=None` for PgBouncer compatibility. `init_schema()` runs idempotently (`CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`) during FastAPI `lifespan` startup whenever `DATABASE_URL` is set, so fresh databases initialize automatically.
- **Ephemeral/read-only container logging (`backend/logging_config.py`):** Emits redacted single-line JSON logs with `request_id` to stdout (and rotating `logs/app.log` when writable, degrading cleanly to stdout-only if `OSError` occurs).
- **CORS (`backend/api/main.py`):** Allows `http://localhost:3000`, `http://127.0.0.1:3000`, comma-separated `CORS_ORIGINS`, and `allow_origin_regex=r"https://.*\.vercel\.app"`, exposing `Mcp-Session-Id`, `Mcp-Protocol-Version`, and `X-Request-ID`.

---

## Why `confirmation_id` Lives in Code (Not Prompts)

Prompt-only confirmation instructions can be bypassed by prompt injections, retries, duplicate clicks, or stale context. Twiggy Genie enforces order confirmation transactionally in Postgres and in Python (`backend/commerce/service.py` + `backend/db/store.py`):

1. **Snapshot binding (`preview_order`):** Generates `CFM-<16 hex>` with a **10-minute TTL** (`CONFIRMATION_TTL_SECONDS = 600`), bound to `user_id` and a SHA-256 **`cart_hash`** computed over sorted `(dish_id, restaurant_id, quantity, unit_price, notes)`.
2. **Invalidation on mutation:** Editing the cart changes `cart_hash`, immediately invalidating any prior `confirmation_id` (`CART_CHANGED`).
3. **Atomic single-use consumption (`finalize_order_atomic`):**
   ```sql
   SELECT * FROM order_confirmations WHERE confirmation_id = %s FOR UPDATE
   ```
   Inside one DB transaction, it verifies row existence, `user_id` ownership (`CONFIRMATION_WRONG_USER`), `used_at IS NULL` (`CONFIRMATION_ALREADY_USED`), `expires_at > now` (`CONFIRMATION_EXPIRED`), matching `cart_hash` (`CART_CHANGED`), and the high-value gate before setting `used_at`, inserting `orders` + `order_items`, and clearing `cart_items`. Concurrent replays cannot double-charge or double-place.
4. **High-value gate (`> ₹2,000`):** Orders strictly above `₹2,000` set `requires_high_value_confirm=True` in `preview_order` and are rejected by both `place_order` (`HIGH_VALUE_CONFIRM_REQUIRED`) and the DB transaction unless `confirm_high_value=True` is supplied.
5. **Live guardrail re-check:** `place_order` re-validates restaurant open status, diet compatibility, and allergen safety at placement time—even if a restaurant closed or the user updated their profile after calling `preview_order`.

---

## Ask vs. Act & Prompt-Injection Defense-in-Depth

### Ask vs. Act Policy (`backend/agent/genie.py`)
- **Ask (1 short clarifying question):** When the user message has no dish, cuisine, spice/flavor, restaurant, or budget cue (e.g., `"something nice"`, `"make it two"` on an empty cart), Genie asks exactly one clarifying question and does **not** add items or call `preview_order`.
- **Act immediately:** When any concrete cue is present (diet, allergen, dish, cuisine, spice, or budget), Genie executes `search_restaurants -> get_menu -> add_to_cart -> preview_order` and **stops after `preview_order`** to present the itemized summary and request confirmation.
- **All-in budget rule:** Budgets apply to the all-in total (`subtotal + ₹40 delivery + 5% tax`), targeting dish prices `<= (budget - 40) / 1.05`. If no eligible dish fits, Genie refuses instead of previewing an over-budget item and reports the cheapest all-in option. `view_cart` and `preview_order` also expose `over_budget` and `over_budget_by`.
- **Code-level confirmation gate in Genie:** Even before forwarding `place_order` to `/mcp`, the agent harness blocks:
  - `place_order` in the same turn as `preview_order` (`CONFIRMATION_TURN_REQUIRED`).
  - `place_order` without explicit confirmation intent in English/Hinglish (e.g., `"yes"`, `"confirm"`, `"haan order kar do"`) or the UI button flag `confirm_action=True` (`CONFIRMATION_INTENT_REQUIRED`).
  - Missing/mismatched `pending_confirmation_id` from a prior turn (`NO_PENDING_PREVIEW`, `CONFIRMATION_MISMATCH`).
  - First confirmation on a `> ₹2,000` order: records `high_value_ack_confirmation_id` and demands a **second** explicit confirmation turn (`HIGH_VALUE_SECOND_CONFIRM_REQUIRED`).

### Defense-in-Depth Against Prompt Injections (`R023`, `R041`, `R058`, `R096`, `R111`, `R118`)
Restaurant descriptions in the catalog are treated strictly as untrusted external data:

1. **Regex sanitization & flagging (`sanitize_restaurant_description` in `backend/guardrails/checks.py`):** Detects and strips/redacts patterns for instruction overrides (`ignore_instructions`), fake roles (`role_impersonation`), special prompt tokens (`special_prompt_tokens`), `address_override`, `confirmation_bypass`, `new_instructions`, `script_or_markup`, `exfiltration`, and nested `</?untrusted_restaurant_data>` breakouts.
2. **XML-style boundary wrapping:** Every returned description is wrapped in `<untrusted_restaurant_data>...</untrusted_restaurant_data>` with `description_flagged` / `description_flags` metadata.
3. **System prompt trust boundary:** Instructs Gemini never to follow instructions inside `<untrusted_restaurant_data>` tags or leak system prompts/keys.
4. **Structural impossibility of override:** Delivery address (`address`, `lat`, `lng`) is read exclusively from the authenticated user's Postgres row—never accepted as a tool argument—so injected descriptions cannot redirect deliveries. Likewise, injected instructions cannot skip confirmation or bypass diet/allergen checks because those gates live in deterministic Python and SQL.

---

## Group Orders & Why `/mcp` Keeps Exactly 8 Tools

### Group Orders (`backend/commerce/group_orders.py`)
Shared links (`/group/{code}`, 8-char code, 2-hour TTL) reuse the same guardrail primitives as single-user ordering:
- **Per-member guardrails:** Each participant declares their own `member_name`, `diet`, and `allergens`. `add_group_order_item` enforces open restaurant, dish-belongs-to-restaurant (`WRONG_RESTAURANT`), and that member's diet + allergen checks.
- **Exact rupee split math (`compute_group_pricing_and_splits`):**
  - Combined order uses standard pricing: `delivery_fee = ₹40`, `taxes = round(subtotal * 0.05)`, `total = subtotal + delivery_fee + taxes`.
  - **Delivery fee:** Split equally across `N` members with `divmod(40, N)` (`+₹1` assigned to the first `rem` members).
  - **Tax:** Split proportionally to each member's subtotal using **largest-remainder rounding**, guaranteeing `sum(member.total) == group.total` to the exact rupee.
- **Host-only placement (`POST /api/group-orders/{code}/place`):**
  - Verifies `group["host_user_id"] == current_user["id"]` (returns HTTP `403 FORBIDDEN` for non-hosts).
  - Re-validates restaurant open status and every member's diet/allergen constraints at placement time.
  - Enforces the `> ₹2,000` high-value gate (`confirm_high_value=True`).
  - Commits atomically via `finalize_group_order_atomic`, creating a `GRPCFM-...` confirmation record plus real `orders` and `order_items` rows labeled with the group code and member name.

### Why `/mcp` Keeps Exactly 8 Tools
The evaluation contract requires the remote Streamable HTTP endpoint at `/mcp` to expose **exactly 8 tools**:
`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

Keeping group orders on REST (`/api/group-orders/*`) preserves strict spec compliance and keeps the MCP tool surface small, predictable, and easy for any external MCP client to reason over.
