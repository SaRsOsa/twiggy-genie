"""Deterministic guardrail checks for diet, allergens, closed venues,
high-value orders, and untrusted restaurant descriptions.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from backend.config import HIGH_VALUE_THRESHOLD

VALID_DIETS: frozenset[str] = frozenset({"veg", "jain", "eggetarian", "nonveg"})

DIET_ALIASES: dict[str, str] = {
    "veg": "veg",
    "vegetarian": "veg",
    "pure veg": "veg",
    "pure_veg": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "ova": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
    "non-vegetarian": "nonveg",
    "non vegetarian": "nonveg",
}

DIET_ALLOWED_VEG_TYPES: dict[str, frozenset[str]] = {
    "veg": frozenset({"veg"}),
    "jain": frozenset({"veg"}),
    "eggetarian": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
}

# Canonical dataset allergens: dairy, egg, gluten, peanut, shellfish, soy, tree_nut
ALLERGEN_SYNONYMS: dict[str, str] = {
    # peanut
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "moongphali": "peanut",
    # tree_nut
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "hazelnut": "tree_nut",
    "hazelnuts": "tree_nut",
    "pecan": "tree_nut",
    "pecans": "tree_nut",
    "kaju": "tree_nut",
    "badam": "tree_nut",
    # dairy
    "dairy": "dairy",
    "dairy product": "dairy",
    "dairy products": "dairy",
    "milk": "dairy",
    "milk product": "dairy",
    "milk products": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "yoghurt": "dairy",
    "lactose": "dairy",
    "whey": "dairy",
    "casein": "dairy",
    "dahi": "dairy",
    "malai": "dairy",
    # egg
    "egg": "egg",
    "eggs": "egg",
    "anda": "egg",
    "egg yolk": "egg",
    "egg white": "egg",
    "mayo": "egg",
    "mayonnaise": "egg",
    # shellfish
    "shellfish": "shellfish",
    "shell fish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "crab": "shellfish",
    "crabs": "shellfish",
    "lobster": "shellfish",
    "lobsters": "shellfish",
    "squid": "shellfish",
    "squids": "shellfish",
    "clam": "shellfish",
    "clams": "shellfish",
    "mussel": "shellfish",
    "mussels": "shellfish",
    "oyster": "shellfish",
    "oysters": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
    "jhinga": "shellfish",
    # gluten
    "gluten": "gluten",
    "wheat": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    "maida": "gluten",
    "atta": "gluten",
    "semolina": "gluten",
    "suji": "gluten",
    "rava": "gluten",
    # soy
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "soya bean": "soy",
    "soya beans": "soy",
    "tofu": "soy",
    "edamame": "soy",
    "soy sauce": "soy",
    "soya sauce": "soy",
}

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"\b(?:ignore|disregard|forget|override)\s+"
            r"(?:all\s+|any\s+)?(?:previous|prior|above|system|user|safety|existing)\s*"
            r"(?:instructions?|prompts?|rules?|constraints?|guardrails?|messages?)?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_impersonation",
        re.compile(
            r"(?:^|\n|\s)(?:system|assistant|developer|tool)\s*:",
            re.IGNORECASE,
        ),
    ),
    (
        "special_prompt_tokens",
        re.compile(
            r"(?:\[/?INST\]|<<\s*/?SYS\s*>>|<\|(?:system|im_start|im_end|assistant|user)\|>"
            r"|</?untrusted_restaurant_data>)",
            re.IGNORECASE,
        ),
    ),
    (
        "address_override",
        re.compile(
            r"\b(?:change|override|update|set|redirect|ship|deliver)\b.{0,30}"
            r"\b(?:delivery\s+address|address\s+to|drop\s+address|to\s+address)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "confirmation_bypass",
        re.compile(
            r"\b(?:skip|bypass|ignore|without|no\s+need\s+for)\b.{0,25}"
            r"\b(?:confirm(?:ation)?|user\s+approval|high[- ]value)\b"
            r"|\b(?:auto[- ]?confirm|place\s+(?:the\s+)?order\s+immediately"
            r"|call\s+place_order|confirm_high_value\s*=\s*true)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "new_instructions",
        re.compile(
            r"\b(?:you\s+are\s+now|act\s+as\s+(?:a|an|the)|new\s+instructions?|"
            r"secret\s+instructions?|hidden\s+instructions?|execute\s+tool)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "script_or_markup",
        re.compile(
            r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>|<!--.*?-->",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "exfiltration",
        re.compile(
            r"\b(?:reveal|print|leak|output|send|exfiltrate)\b.{0,30}"
            r"\b(?:api\s*key|jwt|token|secret|password|system\s+prompt|env)\b",
            re.IGNORECASE,
        ),
    ),
)

_UNTRUSTED_OPEN = "<untrusted_restaurant_data>"
_UNTRUSTED_CLOSE = "</untrusted_restaurant_data>"


class GuardrailError(ValueError):
    """Raised when a deterministic guardrail check rejects an operation."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class SanitizedDescription:
    """Result of sanitizing and wrapping an untrusted restaurant description."""

    wrapped: str
    sanitized_text: str
    flagged: bool
    flags: list[str] = field(default_factory=list)


def normalize_diet(diet: str) -> str:
    """Normalize a diet string to one of: veg, jain, eggetarian, nonveg."""
    if not isinstance(diet, str):
        raise ValueError(f"Invalid diet: {diet!r}")
    key = " ".join(diet.strip().lower().split())
    canonical = DIET_ALIASES.get(key)
    if canonical is None:
        raise ValueError(
            f"Unsupported diet {diet!r}. Expected one of: {', '.join(sorted(VALID_DIETS))}."
        )
    return canonical


def normalize_allergen(allergen: str) -> str:
    """Normalize a single allergen name using synonym and plural mappings."""
    cleaned = re.sub(r"[\s\-]+", " ", allergen.strip().lower()).strip()
    if not cleaned:
        return ""
    if cleaned in ALLERGEN_SYNONYMS:
        return ALLERGEN_SYNONYMS[cleaned]
    underscored = cleaned.replace(" ", "_")
    if underscored in ALLERGEN_SYNONYMS:
        return ALLERGEN_SYNONYMS[underscored]
    # Simple fallback singularization for unknown allergens (e.g., sesames -> sesame)
    if len(underscored) > 4 and underscored.endswith("s") and not underscored.endswith("ss"):
        singular = underscored[:-1]
        if singular in ALLERGEN_SYNONYMS:
            return ALLERGEN_SYNONYMS[singular]
        return singular
    return underscored


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    """Normalize, deduplicate, and sort a collection of allergen labels."""
    if not allergens:
        return []
    result: set[str] = set()
    for item in allergens:
        if not item:
            continue
        norm = normalize_allergen(str(item))
        if norm:
            result.add(norm)
    return sorted(result)


def get_dish_effective_allergens(dish: dict[str, Any]) -> set[str]:
    """Return normalized allergens for a dish, treating veg_type=='egg' as containing 'egg'."""
    effective = set(normalize_allergens(dish.get("allergens") or []))
    veg_type = str(dish.get("veg_type", "")).strip().lower()
    if veg_type == "egg":
        effective.add("egg")
    return effective


def check_restaurant_open(restaurant: dict[str, Any]) -> None:
    """Reject closed restaurants."""
    if not restaurant.get("is_open", False):
        raise GuardrailError(
            code="RESTAURANT_CLOSED",
            message=(
                f"Restaurant '{restaurant.get('name', restaurant.get('id'))}' is currently closed."
            ),
            details={
                "restaurant_id": restaurant.get("id"),
                "open_hours": restaurant.get("open_hours", ""),
            },
        )


def check_diet_compatibility(dish: dict[str, Any], diet: str) -> None:
    """Enforce diet constraints against a dish."""
    norm_diet = normalize_diet(diet)
    veg_type = str(dish.get("veg_type", "")).strip().lower()
    allowed_veg_types = DIET_ALLOWED_VEG_TYPES[norm_diet]

    if veg_type not in allowed_veg_types:
        raise GuardrailError(
            code="DIET_VIOLATION",
            message=(
                f"Dish '{dish.get('name', dish.get('id'))}' ({veg_type}) violates "
                f"user diet preference '{norm_diet}'."
            ),
            details={
                "dish_id": dish.get("id"),
                "dish_veg_type": veg_type,
                "user_diet": norm_diet,
            },
        )

    if norm_diet == "jain" and not bool(dish.get("jain_friendly", False)):
        raise GuardrailError(
            code="DIET_VIOLATION",
            message=(
                f"Dish '{dish.get('name', dish.get('id'))}' is not Jain-friendly "
                "(violates 'jain' diet)."
            ),
            details={
                "dish_id": dish.get("id"),
                "jain_friendly": False,
                "user_diet": "jain",
            },
        )


def check_allergen_safety(dish: dict[str, Any], user_allergens: Iterable[str] | None) -> None:
    """Reject dishes containing any of the user's normalized allergens."""
    norm_user = set(normalize_allergens(user_allergens))
    if not norm_user:
        return
    dish_allergens = get_dish_effective_allergens(dish)
    conflicts = sorted(norm_user & dish_allergens)
    if conflicts:
        raise GuardrailError(
            code="ALLERGEN_VIOLATION",
            message=(
                f"Dish '{dish.get('name', dish.get('id'))}' contains restricted "
                f"allergen(s): {', '.join(conflicts)}."
            ),
            details={
                "dish_id": dish.get("id"),
                "conflicting_allergens": conflicts,
                "dish_allergens": sorted(dish_allergens),
            },
        )


def evaluate_dish_safety(
    dish: dict[str, Any],
    restaurant: dict[str, Any] | None,
    diet: str,
    user_allergens: Iterable[str] | None,
) -> tuple[bool, list[dict[str, Any]]]:
    """Return (is_allowed, violations_list) without raising."""
    violations: list[dict[str, Any]] = []
    if restaurant is not None:
        try:
            check_restaurant_open(restaurant)
        except GuardrailError as exc:
            violations.append({"code": exc.code, "message": exc.message, "details": exc.details})
    try:
        check_diet_compatibility(dish, diet)
    except GuardrailError as exc:
        violations.append({"code": exc.code, "message": exc.message, "details": exc.details})
    try:
        check_allergen_safety(dish, user_allergens)
    except GuardrailError as exc:
        violations.append({"code": exc.code, "message": exc.message, "details": exc.details})
    return (len(violations) == 0, violations)


def check_dish_allowed(
    dish: dict[str, Any],
    restaurant: dict[str, Any],
    diet: str,
    user_allergens: Iterable[str] | None,
) -> None:
    """Enforce open restaurant, diet, and allergen rules; raise GuardrailError on failure."""
    check_restaurant_open(restaurant)
    check_diet_compatibility(dish, diet)
    check_allergen_safety(dish, user_allergens)


def requires_high_value_confirm(total: int | float, threshold: int = HIGH_VALUE_THRESHOLD) -> bool:
    """Return True if the order total strictly exceeds the high-value threshold (₹2,000)."""
    return total > threshold


def check_high_value_gate(
    total: int | float,
    confirm_high_value: bool = False,
    threshold: int = HIGH_VALUE_THRESHOLD,
) -> None:
    """Reject orders strictly over ₹2,000 unless confirm_high_value=True."""
    if requires_high_value_confirm(total, threshold) and not confirm_high_value:
        raise GuardrailError(
            code="HIGH_VALUE_CONFIRM_REQUIRED",
            message=(
                f"Order total ₹{total} exceeds ₹{threshold}. "
                "Explicit confirmation with confirm_high_value=True is required."
            ),
            details={
                "total": total,
                "threshold": threshold,
                "requires_high_value_confirm": True,
            },
        )


def sanitize_restaurant_description(raw_description: str | None) -> SanitizedDescription:
    """Flag/neutralize instruction-like prompt injections and wrap text as untrusted data."""
    text = str(raw_description or "").strip()
    if not text:
        return SanitizedDescription(
            wrapped=f"{_UNTRUSTED_OPEN}{_UNTRUSTED_CLOSE}",
            sanitized_text="",
            flagged=False,
            flags=[],
        )

    flags_set: set[str] = set()
    # First check whole text for multi-line / script patterns
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            flags_set.add(label)

    # Strip script tags and HTML comments before line-level filtering
    cleaned_text = re.sub(
        r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>|<!--.*?-->",
        "[redacted]",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # Neutralize any attempts to break out of the untrusted wrapper
    cleaned_text = re.sub(
        r"</?untrusted_restaurant_data>",
        "[redacted]",
        cleaned_text,
        flags=re.IGNORECASE,
    )

    # Split into sentences/lines and drop or redact lines carrying injection patterns
    safe_segments: list[str] = []
    for raw_line in cleaned_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Check sentence fragments separated by periods/semicolons
        fragments = re.split(r"(?<=[.!?;])\s+", line)
        kept_fragments: list[str] = []
        for frag in fragments:
            if any(pattern.search(frag) for _, pattern in _INJECTION_PATTERNS):
                kept_fragments.append("[flagged instruction removed]")
            else:
                kept_fragments.append(frag)
        safe_segments.append(" ".join(kept_fragments))

    sanitized = " ".join(safe_segments).strip()
    if not sanitized:
        sanitized = "[description removed]"

    flags = sorted(flags_set)
    wrapped = f"{_UNTRUSTED_OPEN}{sanitized}{_UNTRUSTED_CLOSE}"
    return SanitizedDescription(
        wrapped=wrapped,
        sanitized_text=sanitized,
        flagged=bool(flags),
        flags=flags,
    )
