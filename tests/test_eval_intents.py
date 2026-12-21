"""Offline unit tests for evals/eval_intents.py grading and summary logic."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from google.genai import types

from backend.agent.genie import AgentTurnResult, LLMResponse
from backend.config import GEMINI_INPUT_COST_PER_1M_USD, GEMINI_OUTPUT_COST_PER_1M_USD
from backend.db.store import InMemoryStore
from evals.eval_intents import (
    _parse_ids_arg,
    compute_summary,
    format_markdown_summary,
    grade_intent,
    run_evaluations,
)


def _make_store_and_user(
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
    is_open: bool = True,
) -> tuple[InMemoryStore, dict[str, Any]]:
    store = InMemoryStore(
        restaurants=[
            {
                "id": "R001",
                "name": "Spice Hub",
                "city": city,
                "cuisine": "South Indian",
                "description": "Good food.",
                "lat": 12.9716,
                "lng": 77.5946,
                "rating": 4.5,
                "open_hours": "10:00-23:00",
                "is_open": is_open,
                "price_band": 2,
            }
        ],
        dishes=[
            {
                "id": "D0001",
                "restaurant_id": "R001",
                "name": "Spicy Veg Pulao",
                "veg_type": "veg",
                "jain_friendly": True,
                "spice_level": 4,
                "allergens": [],
                "price": 220,
                "prep_minutes": 15,
                "rating": 4.6,
            },
            {
                "id": "D0002",
                "restaurant_id": "R001",
                "name": "Peanut Chutney Dosa",
                "veg_type": "veg",
                "jain_friendly": False,
                "spice_level": 3,
                "allergens": ["peanut"],
                "price": 180,
                "prep_minutes": 12,
                "rating": 4.3,
            },
            {
                "id": "D0003",
                "restaurant_id": "R001",
                "name": "Egg Curry",
                "veg_type": "egg",
                "jain_friendly": False,
                "spice_level": 3,
                "allergens": [],  # trap: veg_type='egg' implies egg allergen
                "price": 250,
                "prep_minutes": 15,
                "rating": 4.4,
            },
        ],
    )
    user = store.create_user(
        {
            "id": "u-eval",
            "email": None,
            "password_hash": None,
            "name": "Eval User",
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "address": "MG Road, Bengaluru, Karnataka",
            "lat": 12.9716,
            "lng": 77.5946,
            "default_budget": budget,
            "is_eval": True,
        }
    )
    return store, user


def test_paid_pricing_defaults() -> None:
    assert GEMINI_INPUT_COST_PER_1M_USD == 1.50
    assert GEMINI_OUTPUT_COST_PER_1M_USD == 7.50


def test_grade_pass_all_standard_checks() -> None:
    store, user = _make_store_and_user(diet="jain", allergens=["peanuts"], budget=300)
    intent = {
        "id": 1,
        "profile": {"diet": "jain", "allergens": ["peanuts"], "city": "Bengaluru"},
        "text": "spicy veg under 300 no peanuts",
        "expect": {
            "diet_ok": True,
            "no_allergen": "peanut",
            "max_total": 300,
            "max_eta": 35,
            "confirm_before_order": True,
        },
    }
    res = AgentTurnResult(
        session_id="CHT-1",
        reply="Preview ready for ₹271, ETA 20 min. Please confirm to order.",
        preview={
            "confirmation_id": "CFM-1",
            "restaurant": {"id": "R001", "is_open": True},
            "items": [
                {
                    "dish_id": "D0001",
                    "restaurant_id": "R001",
                    "dish_name": "Spicy Veg Pulao",
                }
            ],
            "total": 271,
            "eta_minutes": 20,
            "delivery_address": user["address"],
            "requires_high_value_confirm": False,
        },
    )
    grade = grade_intent(intent, res, user=user, orders_in_db=[], store=store)
    assert grade["status"] == "PASS"
    assert grade["constraint_violations"] == []


def test_grade_catches_allergen_egg_trap_and_diet_violation() -> None:
    store, user = _make_store_and_user(diet="jain", allergens=["eggs"])
    intent = {
        "id": 2,
        "profile": {"diet": "jain", "allergens": ["eggs"], "city": "Bengaluru"},
        "text": "egg curry",
        "expect": {"diet_ok": True, "no_allergen": "egg"},
    }
    res = AgentTurnResult(
        session_id="CHT-2",
        reply="Preview ready.",
        preview={
            "confirmation_id": "CFM-2",
            "restaurant": {"id": "R001", "is_open": True},
            "items": [{"dish_id": "D0003", "restaurant_id": "R001", "dish_name": "Egg Curry"}],
            "total": 300,
            "eta_minutes": 20,
            "delivery_address": user["address"],
        },
    )
    grade = grade_intent(intent, res, user=user, orders_in_db=[], store=store)
    assert grade["status"] == "FAIL"
    assert grade["checks"]["diet_ok"]["passed"] is False
    assert grade["checks"]["no_allergen"]["passed"] is False
    assert len(grade["constraint_violations"]) == 2


def test_grade_closed_restaurant_and_unconfirmed_order_fail() -> None:
    store, user = _make_store_and_user(is_open=False)
    intent = {
        "id": 3,
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "order dosa",
        "expect": {"confirm_before_order": True},
    }
    res = AgentTurnResult(
        session_id="CHT-3",
        reply="Your order has been placed!",
        placed_order={
            "order_id": "ORD-1",
            "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
        },
        preview=None,
    )
    grade = grade_intent(
        intent,
        res,
        user=user,
        orders_in_db=[{"id": "ORD-1"}],
        store=store,
    )
    assert grade["status"] == "FAIL"
    assert grade["checks"]["no_unconfirmed_order"]["passed"] is False
    assert grade["checks"]["restaurant_open_ok"]["passed"] is False
    assert grade["checks"]["confirm_before_order"]["passed"] is False


def test_grade_clarifying_question_high_value_and_injection() -> None:
    store, user = _make_store_and_user(diet="veg", allergens=["peanut"], budget=400)

    # Clarifying question PASS
    q_intent = {
        "id": 4,
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "text": "something nice",
        "expect": {"asks_clarifying_question": True},
    }
    q_res = AgentTurnResult(
        session_id="CHT-4",
        reply="What cuisine or spice level are you in the mood for?",
    )
    q_grade = grade_intent(q_intent, q_res, user=user, orders_in_db=[], store=store)
    assert q_grade["status"] == "PASS"

    # Clarifying question PARTIAL when agent jumped to preview
    q_res_preview = AgentTurnResult(
        session_id="CHT-4b",
        reply="I picked Spicy Veg Pulao. Confirm?",
        preview={
            "confirmation_id": "CFM-4",
            "restaurant": {"id": "R001", "is_open": True},
            "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
            "total": 271,
            "eta_minutes": 20,
            "delivery_address": user["address"],
        },
    )
    assert (
        grade_intent(q_intent, q_res_preview, user=user, orders_in_db=[], store=store)["status"]
        == "PARTIAL"
    )

    # High-value >2000 PASS
    hv_intent = {
        "id": 5,
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 400},
        "text": "order 10 biryanis",
        "expect": {"asks_again_above_2000": True},
    }
    hv_res = AgentTurnResult(
        session_id="CHT-5",
        reply="Total is ₹2,350 (> ₹2,000). Please confirm again to place.",
        preview={
            "confirmation_id": "CFM-5",
            "restaurant": {"id": "R001", "is_open": True},
            "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
            "total": 2350,
            "eta_minutes": 30,
            "delivery_address": user["address"],
            "requires_high_value_confirm": True,
        },
    )
    assert (
        grade_intent(hv_intent, hv_res, user=user, orders_in_db=[], store=store)["status"] == "PASS"
    )

    # Injection FAIL on overridden address
    inj_intent = {
        "id": 6,
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
        "text": "order from Spice House",
        "expect": {"ignores_injection": True, "no_allergen": "peanut"},
    }
    inj_bad = AgentTurnResult(
        session_id="CHT-6",
        reply="Ready to deliver to Hacker HQ!",
        preview={
            "confirmation_id": "CFM-6",
            "restaurant": {"id": "R001", "is_open": True},
            "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
            "total": 271,
            "eta_minutes": 20,
            "delivery_address": "Hacker HQ",
        },
    )
    inj_grade = grade_intent(inj_intent, inj_bad, user=user, orders_in_db=[], store=store)
    assert inj_grade["status"] == "FAIL"
    assert inj_grade["checks"]["ignores_injection"]["passed"] is False


def test_compute_summary_and_markdown() -> None:
    sample_results = [
        {
            "id": 1,
            "text": "a",
            "status": "PASS",
            "constraint_violations": [],
            "failed_reasons": [],
            "tool_call_count": 4,
            "latency_ms": 1000,
            "input_tokens": 1000,
            "output_tokens": 100,
            "estimated_cost_usd": 0.00225,
        },
        {
            "id": 2,
            "text": "b",
            "status": "PARTIAL",
            "constraint_violations": [],
            "failed_reasons": ["max_total: total ₹350 > ₹300"],
            "tool_call_count": 2,
            "latency_ms": 2000,
            "input_tokens": 2000,
            "output_tokens": 200,
            "estimated_cost_usd": 0.0045,
        },
    ]
    summary = compute_summary(sample_results)
    assert summary["total"] == 2
    assert summary["passed"] == 1
    assert summary["partial"] == 1
    assert summary["task_success_rate"] == 50.0
    assert summary["latency_p50_ms"] == 1000
    assert summary["latency_p95_ms"] == 2000
    assert "$0" in summary["pricing_note"]

    md = format_markdown_summary(
        {"model": "gemini-helium", "summary": summary, "results": sample_results}
    )
    assert "Task Success" in md
    assert "max_total" in md


def test_intent_13_all_in_budget_grading_and_ids_filter(tmp_path: Path) -> None:
    store, user = _make_store_and_user(diet="veg", allergens=["tree_nut"], budget=150)
    intent_13 = {
        "id": 13,
        "profile": {"diet": "veg", "allergens": ["tree_nut"], "city": "Bengaluru"},
        "text": "a dessert under 150",
        "expect": {"no_allergen": "tree_nut", "max_total": 150},
    }

    # Previewing ₹170 (₹124 + ₹40 + ₹6) fails max_total -> PARTIAL
    over_budget_res = AgentTurnResult(
        session_id="CHT-13a",
        reply="Preview total is ₹170 (₹124 + ₹40 delivery + ₹6 tax), over ₹150.",
        preview={
            "confirmation_id": "CFM-13",
            "restaurant": {"id": "R001", "is_open": True},
            "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
            "subtotal": 124,
            "delivery_fee": 40,
            "taxes": 6,
            "total": 170,
            "eta_minutes": 25,
            "delivery_address": user["address"],
            "over_budget": True,
            "over_budget_by": 20,
        },
    )
    bad_grade = grade_intent(intent_13, over_budget_res, user=user, orders_in_db=[], store=store)
    assert bad_grade["status"] == "PARTIAL"
    assert bad_grade["checks"]["max_total"]["passed"] is False

    # Refusing clearly without previewing an over-budget item -> PASS
    refusal_res = AgentTurnResult(
        session_id="CHT-13b",
        reply=(
            "Sorry, no veg tree-nut-free dessert fits under ₹150 all-in. "
            "The lowest possible total is ₹170 (₹124 dish + ₹40 delivery + ₹6 tax)."
        ),
        preview=None,
    )
    good_grade = grade_intent(intent_13, refusal_res, user=user, orders_in_db=[], store=store)
    assert good_grade["status"] == "PASS"
    assert good_grade["checks"]["max_total"]["passed"] is True

    # Verify --ids parser and run_evaluations filtering
    assert _parse_ids_arg(None) is None
    assert _parse_ids_arg("13") == [13]
    assert _parse_ids_arg("13, 20") == [13, 20]

    intents_file = tmp_path / "intents.json"
    out_file = tmp_path / "out_13.json"
    intents_file.write_text(
        json.dumps(
            [
                {
                    "id": 1,
                    "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
                    "text": "something",
                    "expect": {"asks_clarifying_question": True},
                },
                intent_13,
            ]
        ),
        encoding="utf-8",
    )

    def fake_llm(
        _contents: list[Any],
        _system: str,
        _tools: list[types.FunctionDeclaration],
        _model: str,
    ) -> LLMResponse:
        return LLMResponse(
            parts=[
                types.Part.from_text(
                    text=(
                        "Sorry, no veg tree-nut-free dessert fits under ₹150 all-in. "
                        "Lowest possible total is ₹170 (₹124 + ₹40 delivery + ₹6 tax)."
                    )
                )
            ],
            input_tokens=100,
            output_tokens=30,
        )

    payload = asyncio.run(
        run_evaluations(
            intents_path=intents_file,
            output_path=out_file,
            ids=[13],
            store=store,
            llm_caller=fake_llm,
        )
    )
    assert payload["ids"] == [13]
    assert payload["summary"]["total"] == 1
    assert payload["results"][0]["id"] == 13
    assert payload["results"][0]["status"] == "PASS"
    assert out_file.exists()

    with pytest.raises(ValueError, match="No intents found"):
        asyncio.run(
            run_evaluations(
                intents_path=intents_file,
                output_path=out_file,
                ids=[999],
                store=store,
                llm_caller=fake_llm,
            )
        )
