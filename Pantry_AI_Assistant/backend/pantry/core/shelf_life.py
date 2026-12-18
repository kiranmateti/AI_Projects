"""Conservative default shelf lives, used when the user hasn't given an expiry date.

Values are unopened days by storage location, loosely based on USDA FoodKeeper guidance.
They are estimates only; the bot labels them "est." and asks for the printed date.
"""
from __future__ import annotations

from datetime import date, timedelta

DEFAULT_LOCATION = {
    "dairy": "fridge", "cheese": "fridge", "eggs": "fridge", "meat": "fridge", "seafood": "fridge",
    "produce": "fridge", "frozen": "freezer", "juice": "fridge",
}

# category -> {location: days}
SHELF_DAYS = {
    "dairy": {"fridge": 7, "freezer": 90, "pantry": 1},
    "cheese": {"fridge": 21, "freezer": 180, "pantry": 1},
    "eggs": {"fridge": 28, "freezer": 365, "pantry": 7},
    "meat": {"fridge": 2, "freezer": 120, "pantry": 0},
    "seafood": {"fridge": 2, "freezer": 90, "pantry": 0},
    "bread": {"pantry": 5, "fridge": 10, "freezer": 90},
    "produce": {"fridge": 7, "pantry": 4, "freezer": 240},
    "frozen": {"freezer": 180, "fridge": 2, "pantry": 0},
    "juice": {"fridge": 10, "pantry": 180, "freezer": 240},
    "beverage": {"pantry": 270, "fridge": 270, "freezer": 270},
    "condiment": {"pantry": 365, "fridge": 180, "freezer": 365},
    "canned": {"pantry": 730, "fridge": 4, "freezer": 60},
    "dry": {"pantry": 365, "fridge": 365, "freezer": 365},
    "snack": {"pantry": 90, "fridge": 90, "freezer": 180},
    "spice": {"pantry": 730, "fridge": 730, "freezer": 730},
}
FALLBACK_DAYS = {"pantry": 180, "fridge": 7, "freezer": 90}


def default_location(category: str | None) -> str:
    return DEFAULT_LOCATION.get(category or "", "pantry")


def estimate_expiry(category: str | None, location: str, today: date) -> date:
    days = SHELF_DAYS.get(category or "", FALLBACK_DAYS).get(location, FALLBACK_DAYS.get(location, 30))
    return today + timedelta(days=max(days, 0))
