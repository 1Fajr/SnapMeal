"""
Goal Matching Module (SDD 5.7) - Member 2.

Filters and ranks candidate recipes for one user:
  1. Excludes (or flags) any recipe with an ingredient that matches the user's allergies.
  2. Excludes any recipe that violates the user's diet_type.
  3. Scores the remaining safe recipes by how close their per-serving nutrition is
     to the user's per-meal share of the daily targets, and sorts them (best first).

The allergy and diet rules are imported from the Ingredient Swaps module (Jana), so a
recipe and its substitutes are checked with exactly the same rules.

Main entry points:
  - match_recipes(candidates, allergies, diet_type, targets)   pure function, no database
  - match_recipes_for_user(conn, user_id, candidates)           loads the profile, then calls match_recipes

Expected candidate format (same as ai_nutrition.validate_recipes_json output):
  {
    "title": "Lentil Soup",
    "servings": 2,
    "ingredients": ["lentils", "onion"]          # strings or {"name": ...} dicts
    "instructions": [...],
    "nutrition": {"calories": 800, "protein_g": 40,
                  "carbohydrates_g": 120, "fat_g": 12}   # totals for the whole recipe
  }
"""
from typing import Any, Dict, Iterable, List, Optional

from ingredient_swaps import matches_allergy, normalize, violates_diet

# How the daily targets are split into one meal (SDD 5.7: "per-meal share").
MEALS_PER_DAY = 3

# Allergy handling modes (SDD 5.7: "exclude the recipe (or flag it as unsafe)").
MODE_EXCLUDE = "exclude"
MODE_FLAG = "flag"

# Recipe nutrition key  ->  USERS column with the daily target
TARGET_FIELDS = {
    "calories": "daily_calorie_goal",
    "protein_g": "daily_protein_goal",
    "carbohydrates_g": "daily_carbs_goal",
    "fat_g": "daily_fat_goal",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ingredient_names(recipe: Dict[str, Any]) -> List[str]:
    """Return the recipe's ingredient names as plain strings."""
    names = []
    for item in recipe.get("ingredients") or []:
        name = item.get("name", "") if isinstance(item, dict) else item
        name = normalize(name)
        if name:
            names.append(name)
    return names


def find_allergens(recipe: Dict[str, Any], allergies: Iterable[str]) -> List[str]:
    """Return the recipe ingredients that are unsafe for the given allergies."""
    allergies = list(allergies or [])
    if not allergies:
        return []
    return [name for name in _ingredient_names(recipe) if matches_allergy(name, allergies)]


def find_diet_violations(recipe: Dict[str, Any], diet_type: Optional[str]) -> List[str]:
    """Return the recipe ingredients that are not allowed in the user's diet."""
    return [name for name in _ingredient_names(recipe) if violates_diet(name, diet_type)]


def per_meal_targets(targets: Optional[Dict[str, Any]],
                     meals_per_day: int = MEALS_PER_DAY) -> Dict[str, float]:
    """Convert daily targets into one meal's share.

    `targets` may use either USERS column names (daily_calorie_goal, ...) or
    nutrition keys (calories, protein_g, ...). Missing or zero targets are skipped.
    """
    if not isinstance(meals_per_day, int) or meals_per_day <= 0:
        raise ValueError("meals_per_day must be a positive integer")

    result = {}
    for key, column in TARGET_FIELDS.items():
        value = (targets or {}).get(column, (targets or {}).get(key))
        if value is None:
            continue
        value = float(value)
        if value > 0:
            result[key] = round(value / meals_per_day, 2)
    return result


def per_serving_nutrition(recipe: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Return per-serving nutrition, or None if the recipe has no usable values."""
    nutrition = recipe.get("nutrition")
    servings = recipe.get("servings") or 1
    if not isinstance(nutrition, dict):
        return None
    try:
        servings = float(servings)
        if servings <= 0:
            return None
        values = {key: float(nutrition[key]) / servings for key in TARGET_FIELDS}
    except (KeyError, TypeError, ValueError):
        return None
    if any(v < 0 for v in values.values()):
        return None
    return values


def goal_score(nutrition: Optional[Dict[str, float]], meal_targets: Dict[str, float]) -> Optional[float]:
    """Score from 0 to 100: how close a serving is to the per-meal targets.

    For each nutrient with a target: error = |value - target| / target.
    score = 100 * (1 - average error), never below 0.
    Returns None when the recipe has no nutrition data or the user has no targets.
    """
    if not nutrition or not meal_targets:
        return None
    errors = [abs(nutrition[key] - target) / target for key, target in meal_targets.items()]
    average_error = sum(errors) / len(errors)
    return round(max(0.0, 100.0 * (1.0 - average_error)), 1)


# ---------------------------------------------------------------------------
# Main logic (pure, no database)
# ---------------------------------------------------------------------------
def match_recipes(candidates: Iterable[Dict[str, Any]],
                  allergies: Iterable[str] = (),
                  diet_type: Optional[str] = None,
                  targets: Optional[Dict[str, Any]] = None,
                  allergy_mode: str = MODE_EXCLUDE,
                  meals_per_day: int = MEALS_PER_DAY) -> Dict[str, Any]:
    """Filter and rank candidate recipes (SDD 5.7 algorithm).

    Returns:
      {
        "recipes":  [...]  safe (and, in flag mode, flagged) recipes, best match first.
                           Each recipe gets: goal_score, goal_match (True/False/None),
                           allergy_warning (list of unsafe ingredients, empty if safe).
        "excluded": [{"title": ..., "reason": ..., "ingredients": [...]}, ...]
      }
    """
    if allergy_mode not in (MODE_EXCLUDE, MODE_FLAG):
        raise ValueError("allergy_mode must be 'exclude' or 'flag'")

    allergies = [a for a in (allergies or []) if normalize(a)]
    meal_targets = per_meal_targets(targets, meals_per_day)

    kept, excluded = [], []
    for recipe in candidates or []:
        if not isinstance(recipe, dict):
            continue  # invalid item: skipped, never crashes the request
        title = recipe.get("title", "Untitled recipe")

        unsafe = find_allergens(recipe, allergies)
        if unsafe and allergy_mode == MODE_EXCLUDE:
            excluded.append({"title": title, "reason": "allergy", "ingredients": unsafe})
            continue

        not_allowed = find_diet_violations(recipe, diet_type)
        if not_allowed:
            excluded.append({"title": title, "reason": "diet_type", "ingredients": not_allowed})
            continue

        score = goal_score(per_serving_nutrition(recipe), meal_targets)
        result = dict(recipe)
        result["goal_score"] = score
        result["goal_match"] = None if score is None else score >= 70
        result["allergy_warning"] = unsafe
        kept.append(result)

    # Order: safe before flagged, then highest score first, unscored recipes last.
    # sorted() is stable, so recipes with equal keys keep the AI's original order.
    kept.sort(key=lambda r: (
        bool(r["allergy_warning"]),
        r["goal_score"] is None,
        -(r["goal_score"] or 0),
    ))
    return {"recipes": kept, "excluded": excluded}


# ---------------------------------------------------------------------------
# Database entry point (called by the AI Recommendation module)
# ---------------------------------------------------------------------------
def match_recipes_for_user(conn, user_id: int, candidates: Iterable[Dict[str, Any]],
                           allergy_mode: str = MODE_EXCLUDE) -> Dict[str, Any]:
    """Load the user's diet, targets and allergies, then filter and rank the candidates."""
    from database.data_access import get_allergies, get_user_by_id

    user = get_user_by_id(conn, user_id)
    if not user:
        raise ValueError(f"User {user_id} not found")

    return match_recipes(
        candidates,
        allergies=get_allergies(conn, user_id),
        diet_type=user.get("diet_type"),
        targets=user,
        allergy_mode=allergy_mode,
    )
