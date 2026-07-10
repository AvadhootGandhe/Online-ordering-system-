"""
planner/nutrition.py

Rule-based nutrition engine. No LLM involved here — pure deterministic
logic, so results are explainable and reproducible (important for a
"meal planner" where users expect consistent, auditable numbers).
"""

from dataclasses import dataclass
from typing import Literal

Goal = Literal["lose_weight", "maintain", "gain_muscle"]


@dataclass
class UserProfile:
    weight_kg: float
    height_cm: float
    age: int
    gender: Literal["male", "female"]
    activity_level: Literal["sedentary", "light", "moderate", "active"]
    goal: Goal
    diet: Literal["veg", "non_veg"]
    meals_per_day: int = 3
    budget_per_meal: float = 300.0


ACTIVITY_MULTIPLIERS = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
}

GOAL_CALORIE_ADJUST = {
    "lose_weight": -0.20,   # 20% deficit
    "maintain": 0.0,
    "gain_muscle": 0.15,    # 15% surplus
}

# Macro split (protein/carbs/fat) as % of total calories, per goal
GOAL_MACRO_SPLIT = {
    "lose_weight": {"protein": 0.35, "carbs": 0.35, "fat": 0.30},
    "maintain": {"protein": 0.25, "carbs": 0.50, "fat": 0.25},
    "gain_muscle": {"protein": 0.30, "carbs": 0.45, "fat": 0.25},
}

# How daily calories split across meals (assumes 3 meals if not otherwise sized)
MEAL_SPLIT_3 = {"breakfast": 0.30, "lunch": 0.40, "dinner": 0.30}
MEAL_SPLIT_4 = {"breakfast": 0.25, "lunch": 0.35, "snack": 0.10, "dinner": 0.30}


def bmr_mifflin_st_jeor(profile: UserProfile) -> float:
    """Mifflin-St Jeor equation — standard, well-validated BMR formula."""
    base = 10 * profile.weight_kg + 6.25 * profile.height_cm - 5 * profile.age
    return base + (5 if profile.gender == "male" else -161)


def daily_calorie_target(profile: UserProfile) -> float:
    bmr = bmr_mifflin_st_jeor(profile)
    tdee = bmr * ACTIVITY_MULTIPLIERS[profile.activity_level]
    adjusted = tdee * (1 + GOAL_CALORIE_ADJUST[profile.goal])
    return round(adjusted)


def macro_targets(daily_calories: float, goal: Goal) -> dict:
    split = GOAL_MACRO_SPLIT[goal]
    return {
        "protein_g": round((daily_calories * split["protein"]) / 4),  # 4 kcal/g
        "carbs_g": round((daily_calories * split["carbs"]) / 4),
        "fat_g": round((daily_calories * split["fat"]) / 9),          # 9 kcal/g
    }


def per_meal_targets(profile: UserProfile) -> dict:
    """
    Returns a dict of meal_name -> {calories, protein_g, carbs_g, fat_g, budget}
    """
    daily_cal = daily_calorie_target(profile)
    daily_macros = macro_targets(daily_cal, profile.goal)

    split = MEAL_SPLIT_4 if profile.meals_per_day == 4 else MEAL_SPLIT_3

    plan = {}
    for meal, pct in split.items():
        plan[meal] = {
            "calories": round(daily_cal * pct),
            "protein_g": round(daily_macros["protein_g"] * pct),
            "carbs_g": round(daily_macros["carbs_g"] * pct),
            "fat_g": round(daily_macros["fat_g"] * pct),
            "budget": profile.budget_per_meal,
        }
    plan["_daily_totals"] = {"calories": daily_cal, **daily_macros}
    return plan


def score_item(item: dict, target: dict) -> float:
    """
    Lower score = better match. Weighted absolute deviation from
    calorie/protein/carb/fat targets, penalizing price overage.
    """
    cal_dev = abs(item["calories"] - target["calories"]) / max(target["calories"], 1)
    protein_dev = abs(item["protein_g"] - target["protein_g"]) / max(target["protein_g"], 1)
    carbs_dev = abs(item["carbs_g"] - target["carbs_g"]) / max(target["carbs_g"], 1)
    fat_dev = abs(item["fat_g"] - target["fat_g"]) / max(target["fat_g"], 1)

    price_penalty = 0.0
    if item["price"] > target["budget"]:
        price_penalty = (item["price"] - target["budget"]) / target["budget"]

    # Protein weighted highest — most fitness-relevant macro to hit accurately
    return (
        0.35 * cal_dev
        + 0.30 * protein_dev
        + 0.15 * carbs_dev
        + 0.10 * fat_dev
        + 0.10 * price_penalty
    )
