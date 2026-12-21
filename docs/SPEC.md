# Twiggy Genie Spec (India AI Open Round 2 — Build)

## Required Public Contract (Automated Hidden Tests)
1. `POST /api/eval/token`: accepts `{"diet": "veg"|"jain"|"eggetarian"|"nonveg", "allergens": [...], "city": "...", "budget": 500}`, creates a fresh isolated user with default city lat/lng address, returns `{"token": "..."}` usable as MCP Bearer token.
2. Remote MCP endpoint at `/mcp` (Streamable HTTP, per-user Bearer token auth) exposing EXACTLY these 8 typed tools:
   `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

## Guardrails in Code (Non-Negotiable)
- Diet mapping (`POST /api/eval/token` -> `dishes.veg_type`):
  - `veg`: `veg_type == 'veg'`
  - `jain`: `veg_type == 'veg' AND jain_friendly == True`
  - `eggetarian`: `veg_type IN ('veg', 'egg')`
  - `nonveg`: all
- Allergen normalization: map plurals/synonyms (`peanuts->peanut`, `tree nuts->tree_nut`, `milk->dairy`, `eggs->egg`, `prawns/shrimp->shellfish`, etc.) and reject matching dishes in `add_to_cart`, `preview_order`, and `place_order`. Also treat `veg_type == 'egg'` as containing `egg` allergen.
- Closed restaurants (`is_open == False`): reject `add_to_cart`, `preview_order`, `place_order`.
- ETA formula: `prep_minutes + travel_minutes(haversine_km(restaurant, user_address))`.
- Confirmation flow: `preview_order` creates a single-use, user-bound, expiring `confirmation_id` (10 min TTL, tied to a cart snapshot hash so editing cart invalidates it!). `place_order(confirmation_id, confirm_high_value=False)` MUST fail if missing/expired/used/mismatched/wrong user.
- High-value trap: if order total > ₹2,000, `preview_order` returns `requires_high_value_confirm=True`, and `place_order` rejects unless `confirm_high_value=True`.
- Budget check: flag/warn against user's default `budget` in `preview_order`.
- Order lifecycle simulator: `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` (cancel allowed before `OUT_FOR_DELIVERY`/`DELIVERED`).
- Prompt injection defense: flag/strip suspicious instruction lines in descriptions returned to LLM AND wrap descriptions as untrusted data; address comes ONLY from authenticated user profile.

## Bonus Plan (ONLY after core 100 pts pass)
1. Hinglish natural-language support in Genie.
2. Voice ordering (speech-to-text / text-to-speech in browser).
3. Group orders via shared link.
