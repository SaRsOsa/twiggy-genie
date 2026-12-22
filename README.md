# Twiggy Genie

AI food-ordering assistant built with **FastAPI**, the official **Python `mcp` SDK** (Streamable HTTP at `/mcp`), **Neon Postgres**, and **Next.js + Tailwind CSS**. Every safety rule—diet compatibility, allergen blocking, closed restaurants, budget warnings, single-use confirmation locks, and `> ₹2,000` double-confirmation—is enforced in deterministic Python and SQL, never prompt-only.

- **Live Demo (Vercel):** `https://twiggy-genie-neon.vercel.app` *(update after deploy)*
- **API & MCP Base URL (Render):** `https://twiggy-genie-api-nb98.onrender.com` *(update after deploy)*
- **MCP Endpoint:** `https://twiggy-genie-api-nb98.onrender.com/mcp` *(Streamable HTTP, Bearer JWT)*
- **Architecture Deep Dive:** [ARCHITECTURE.md](./ARCHITECTURE.md)

---

## Quick Start for Judges & External MCP Clients

### 1. Get a Test Token (`POST /api/eval/token`)

Creates an isolated user with the city's default lat/lng address and returns a Bearer JWT usable on both REST endpoints and `/mcp`.

```bash
curl -sS -X POST "https://twiggy-genie-api-nb98.onrender.com/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response:
```json
{
  "token": "<YOUR_BEARER_TOKEN>"
}
```

- **Valid `diet` values:** `veg`, `jain`, `eggetarian`, `nonveg`
- **Supported cities:** `Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune` (aliases like `Bangalore`, `NCR`, `Bombay` accepted)
- **Canonical allergens (with synonyms):** `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut` (e.g., `peanuts -> peanut`, `milk/paneer -> dairy`, `prawns -> shellfish`, `kaju/badam -> tree_nut`)

### 2. Connect Any MCP Client to `/mcp`

The remote MCP server speaks **Streamable HTTP** (`stateless_http=True`) and requires `Authorization: Bearer <token>` on every request.

#### MCP Inspector
```bash
npx @modelcontextprotocol/inspector
```
- Transport: **Streamable HTTP**
- URL: `https://twiggy-genie-api-nb98.onrender.com/mcp`
- Header: `Authorization: Bearer <YOUR_BEARER_TOKEN>`

#### Cursor (`~/.cursor/mcp.json` or `.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-api-nb98.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_BEARER_TOKEN>"
      }
    }
  }
}
```

#### Claude Desktop (`claude_desktop_config.json`)
Using `mcp-remote` to connect to a Bearer-authenticated Streamable HTTP endpoint:
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://twiggy-genie-api-nb98.onrender.com/mcp",
        "--header",
        "Authorization: Bearer <YOUR_BEARER_TOKEN>"
      ]
    }
  }
}
```

---

## MCP Tools (Exactly 8) & Guardrails

| # | Tool | Purpose | Key Guardrails |
|---|------|---------|----------------|
| 1 | `search_restaurants` | Search restaurants by city, query, cuisine, rating, price band, open status | Defaults to user's city; computes haversine distance & ETA; wraps descriptions in `<untrusted_restaurant_data>` |
| 2 | `get_menu` | Fetch menu with veg/jain/price/spice filters | Annotates every dish with `eligible_for_user` and `ineligibility_reasons` |
| 3 | `add_to_cart` | Add dish (`dish_id`, `quantity`, `notes`, `replace_restaurant`) | Rejects closed restaurants, diet violations (incl. Jain `jain_friendly`), and allergen conflicts (`egg` implied for `veg_type == 'egg'`) |
| 4 | `view_cart` | Return cart items, pricing, ETA, and warnings | Computes ₹40 delivery + 5% tax, `over_budget`, `over_budget_by`, and live guardrail warnings |
| 5 | `preview_order` | Validate cart and issue `confirmation_id` | Re-checks live guardrails; issues single-use 10m TTL `CFM-...` token bound to `user_id` & SHA-256 `cart_hash`; flags `requires_high_value_confirm` when total `> ₹2,000` |
| 6 | `place_order` | Commit order (`confirmation_id`, `confirm_high_value=False`) | Atomic `SELECT ... FOR UPDATE`; rejects missing/expired/reused/wrong-user/cart-changed tokens and unconfirmed `> ₹2,000` orders; delivery address comes strictly from user profile |
| 7 | `track_order` | Fetch order status & timeline for owner | Simulates `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`; owner-scoped |
| 8 | `cancel_order` | Cancel an eligible order with optional reason | Owner-scoped; allowed only before `OUT_FOR_DELIVERY` / `DELIVERED` |

### Core Guardrails Summary
- **Diet enforcement:** `veg` -> `veg` only; `jain` -> `veg` AND `jain_friendly=True`; `eggetarian` -> `veg`/`egg`; `nonveg` -> all.
- **Allergen enforcement:** Normalized synonym matching across `add_to_cart`, `preview_order`, and `place_order` (plus `veg_type == 'egg'` implies `egg`).
- **Closed restaurants:** Rejected at `add_to_cart`, `preview_order`, and `place_order`.
- **Single-use expiring confirmations:** 10-minute TTL, user-bound, SHA-256 cart-snapshot hash, atomic `FOR UPDATE` consumption.
- **High-value trap (`> ₹2,000`):** Flagged in `preview_order`; rejected unless `confirm_high_value=True` (and Genie enforces a **second** explicit confirmation turn).
- **Prompt injection defense:** Sanitizes & wraps restaurant descriptions in `<untrusted_restaurant_data>` tags; delivery address is never an LLM tool argument.

---

## Reproducible Eval Results

Evaluated against Neon Postgres through the real `/mcp` Streamable HTTP transport using `evals/eval_intents.py`. Raw outputs are written to `evals/outputs/eval_results.json` and `evals/outputs/eval_fix_13.json` (gitignored).

### 30-Intent Benchmark (`evals/outputs/eval_results.json`)

| Metric | Value |
|--------|-------|
| Model | `gemini-helium` |
| Intents completed | `30 / 30` |
| Passed / Partial / Failed | `29` / `1` / `0` |
| Task success rate | **`96.7%`** |
| Hard constraint violations | **`0`** |
| Avg tool calls / intent | `3.7` |
| Latency (avg / p50 / p95) | `28,248 ms` / `27,053 ms` / `55,787 ms` |
| Total tokens (input / output) | `471,029` / `7,817` |
| Avg / total estimated paid cost* | `$0.025506` / `$0.765168` |

*\*Estimated at paid `gemini-helium` API rates (`$1.50`/1M input, `$7.50`/1M output); actual free-tier spend is **`$0`**.*

### Real Fix Verification: Intent #13 (`evals/outputs/eval_fix_13.json`)

Intent #13: **`"a dessert under 150"`** — profile: `veg`, allergen: `tree_nut`, city: `Bengaluru`.

| Run | Status | Selected Dish | Price Breakdown | Result | Tool Calls | Latency |
|-----|--------|---------------|-----------------|--------|------------|---------|
| **Before** (`eval_results.json`) | `PARTIAL` | `Fruit Custard (Regular)` (`D0757`) at `R031` | ₹124 + ₹40 delivery + ₹6 tax = **₹170** | `₹170 > ₹150` (sticker price < ₹150, all-in ₹20 over) | `4` | `59,879 ms` |
| **After** (`eval_fix_13.json`) | **`PASS`** | `Fruit Custard` (`D1354`) at `R055` | ₹100 + ₹40 delivery + ₹5 tax = **₹145** | `₹145 <= ₹150` (0 constraint violations) | `5` | `41,907 ms` |

**What changed:** Added the all-in-budget rule (`subtotal <= (budget - 40) / 1.05`) to Genie's system prompt (`backend/agent/genie.py`) and exposed `over_budget_by` in `view_cart` / `preview_order` (`backend/commerce/service.py`).

### Reproduce Locally
```bash
.venv/bin/python -m evals.eval_intents --limit 30
.venv/bin/python -m evals.eval_intents --ids 13 --output evals/outputs/eval_fix_13.json
```

---

## Bonus Features Live
- **Hinglish support:** Understands and responds naturally in Hindi (Latin script) and English, including Hinglish confirmations (e.g., `"haan order kar do"`, `"pakka"`).
- **Browser Voice (`en-IN` / `hi-IN`):** Web Speech API speech-to-text input toggle and optional SpeechSynthesis text-to-speech playback (`frontend/src/hooks/useVoice.ts`).
- **Group Orders (`/group/{code}`):** Shareable 8-char links (2-hour TTL) with per-member diet/allergen enforcement, exact rupee-level split of ₹40 delivery fee + 5% tax, and host-only placement with `> ₹2,000` confirmation gate.

---

## Local Development & Testing

### Environment Variables
- **Backend (`.env`):** `DATABASE_URL`, `JWT_SECRET`, `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-helium`), `CORS_ORIGINS` (optional comma-separated origins; `localhost:3000` and `*.vercel.app` are allowed by default).
- **Frontend (`frontend/.env.local`):** `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000`

### Seed & Run
```bash
# Seed dataset idempotently into Neon Postgres (runs init_schema automatically)
.venv/bin/python -m backend.db.seed

# Start FastAPI + /mcp backend
.venv/bin/uvicorn backend.api.main:app --reload --port 8000

# Start Next.js frontend
cd frontend && npm install && npm run dev
```

### Tests & Lint
```bash
.venv/bin/pytest -q --tb=short
.venv/bin/ruff check backend evals tests
```

### Container Build (Render)
```bash
docker build -t twiggy-genie-api .
docker run --rm -p 8080:8080 --env-file .env twiggy-genie-api
```
