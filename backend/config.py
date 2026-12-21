"""Application configuration and constants."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATABASE_URL: str = os.getenv("DATABASE_URL", "")
JWT_SECRET: str = os.getenv("JWT_SECRET", "dev-only-insecure-secret-change-me")
JWT_ALGORITHM: str = "HS256"
JWT_EXPIRE_HOURS: int = int(os.getenv("JWT_EXPIRE_HOURS", "24"))

CONFIRMATION_TTL_SECONDS: int = int(os.getenv("CONFIRMATION_TTL_SECONDS", "600"))
HIGH_VALUE_THRESHOLD: int = 2000

DELIVERY_FEE_INR: int = 40
TAX_RATE: float = 0.05

# Default city center coordinates (lat, lng, default display address)
CITY_CENTERS: dict[str, dict[str, float | str]] = {
    "Bengaluru": {
        "lat": 12.9716,
        "lng": 77.5946,
        "address": "MG Road, Bengaluru, Karnataka",
    },
    "Chennai": {
        "lat": 13.0827,
        "lng": 80.2707,
        "address": "Anna Salai, Chennai, Tamil Nadu",
    },
    "Delhi": {
        "lat": 28.6139,
        "lng": 77.2090,
        "address": "Connaught Place, New Delhi, Delhi",
    },
    "Hyderabad": {
        "lat": 17.3850,
        "lng": 78.4867,
        "address": "Banjara Hills, Hyderabad, Telangana",
    },
    "Mumbai": {
        "lat": 19.0760,
        "lng": 72.8777,
        "address": "Bandra West, Mumbai, Maharashtra",
    },
    "Pune": {
        "lat": 18.5204,
        "lng": 73.8567,
        "address": "FC Road, Pune, Maharashtra",
    },
}

CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "chennai": "Chennai",
    "madras": "Chennai",
    "maa": "Chennai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "del": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bom": "Mumbai",
    "pune": "Pune",
    "poona": "Pune",
    "pnq": "Pune",
}

DATA_DIR: Path = BASE_DIR / "data" / "twiggy_genie_v1"
RESTAURANTS_JSON: Path = DATA_DIR / "restaurants.json"
DISHES_JSON: Path = DATA_DIR / "dishes.json"

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-helium")
GEMINI_THINKING_LEVEL: str = os.getenv("GEMINI_THINKING_LEVEL", "minimal")
# Estimated paid API rates for gemini-helium (USD per 1M tokens).
# Note: Free-tier actual spend is $0; evals report estimated paid cost for transparency.
GEMINI_INPUT_COST_PER_1M_USD: float = float(os.getenv("GEMINI_INPUT_COST_PER_1M_USD", "1.50"))
GEMINI_OUTPUT_COST_PER_1M_USD: float = float(os.getenv("GEMINI_OUTPUT_COST_PER_1M_USD", "7.50"))
