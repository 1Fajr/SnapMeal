from typing import Any, Dict, List, Optional

try:
    from database.data_access import (
        get_allergies,
        get_or_create_ingredient,
        get_recipe,
        get_user_by_id,
        update_recipe_servings_and_nutrition,
    )
except ImportError:
    from data_access import (
        get_allergies,
        get_or_create_ingredient,
        get_recipe,
        get_user_by_id,
        update_recipe_servings_and_nutrition,
    )

try:
    from ai_nutrition import calculate_nutrition
except ImportError:
    calculate_nutrition = None


SWAP_CATALOG: Dict[str, List[Dict[str, Any]]] = {
    "milk": [
        {
            "name": "almond milk",
            "category": "plant_milk",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan"],
            "allergens": ["nuts", "tree nuts", "almond"],
            "nutrition_delta": {"calories": -15, "protein_g": -2.0, "carbohydrates_g": -3.0, "fat_g": -0.5},
        },
        {
            "name": "oat milk",
            "category": "plant_milk",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": ["gluten", "oats"],
            "nutrition_delta": {"calories": 5, "protein_g": -1.5, "carbohydrates_g": 4.0, "fat_g": -1.0},
        },
    ],
    "cheese": [
        {
            "name": "spinach",
            "category": "vegetable",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": [],
            "nutrition_delta": {"calories": -80, "protein_g": -4.0, "carbohydrates_g": -2.0, "fat_g": -6.5},
        },
        {
            "name": "tofu",
            "category": "legume",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": ["soy"],
            "nutrition_delta": {"calories": -45, "protein_g": 1.0, "carbohydrates_g": -1.0, "fat_g": -4.5},
        },
    ],
    "pasta": [
        {
            "name": "lentils",
            "category": "legume",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": ["legumes"],
            "nutrition_delta": {"calories": -20, "protein_g": 4.0, "carbohydrates_g": -6.0, "fat_g": -0.5},
        },
        {
            "name": "spinach",
            "category": "vegetable",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": [],
            "nutrition_delta": {"calories": -110, "protein_g": -2.0, "carbohydrates_g": -22.0, "fat_g": -0.5},
        },
    ],
    "rice": [
        {
            "name": "lentils",
            "category": "legume",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": ["legumes"],
            "nutrition_delta": {"calories": -10, "protein_g": 3.5, "carbohydrates_g": -5.0, "fat_g": -0.3},
        },
        {
            "name": "spinach",
            "category": "vegetable",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": [],
            "nutrition_delta": {"calories": -100, "protein_g": -1.5, "carbohydrates_g": -20.0, "fat_g": -0.3},
        },
    ],
    "peanut butter": [
        {
            "name": "almond milk",
            "category": "plant_milk",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan"],
            "allergens": ["nuts", "tree nuts", "almond"],
            "nutrition_delta": {"calories": -60, "protein_g": -3.0, "carbohydrates_g": -2.0, "fat_g": -5.0},
        },
        {
            "name": "olive oil",
            "category": "oil",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": [],
            "nutrition_delta": {"calories": 20, "protein_g": -4.0, "carbohydrates_g": -3.0, "fat_g": 5.5},
        },
    ],
    "egg": [
        {
            "name": "tofu",
            "category": "legume",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": ["soy"],
            "nutrition_delta": {"calories": -10, "protein_g": 1.0, "carbohydrates_g": 0.5, "fat_g": -1.5},
        },
        {
            "name": "lentils",
            "category": "legume",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": ["legumes"],
            "nutrition_delta": {"calories": 15, "protein_g": 2.5, "carbohydrates_g": 4.0, "fat_g": -3.5},
        },
    ],
    "chicken breast": [
        {
            "name": "salmon",
            "category": "fish",
            "diet_tags": ["balanced", "low_carb", "keto"],
            "allergens": ["fish"],
            "nutrition_delta": {"calories": 40, "protein_g": -4.0, "carbohydrates_g": 0.0, "fat_g": 6.0},
        },
        {
            "name": "lentils",
            "category": "legume",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": ["legumes"],
            "nutrition_delta": {"calories": -30, "protein_g": -8.0, "carbohydrates_g": 12.0, "fat_g": -2.0},
        },
    ],
}

ALLERGEN_KEYWORDS: Dict[str, List[str]] = {
    "dairy": ["milk", "cheese", "butter", "cream", "yogurt", "whey", "casein", "dairy"],
    "gluten": ["pasta", "wheat", "barley", "rye", "bread", "flour", "gluten", "oat"],
    "nuts": ["peanut", "almond", "walnut", "cashew", "pecan", "pistachio", "nut"],
    "eggs": ["egg", "eggs"],
    "fish": ["salmon", "tuna", "cod", "fish"],
    "soy": ["soy", "tofu", "edamame"],
}


def _normalize_name(value: Optional[str]) -> str:
    if not value:
        return ""
    return " ".join(value.strip().lower().split())


def is_ingredient_allergenic(
    ingredient_name: str,
    allergies: List[str],
    category: Optional[str] = None,
    extra_allergens: Optional[List[str]] = None,
) -> bool:
    norm_name = _normalize_name(ingredient_name)
    norm_cat = _normalize_name(category)
    norm_extra = [_normalize_name(a) for a in (extra_allergens or []) if _normalize_name(a)]

    for allergy in allergies:
        a = _normalize_name(allergy)
        if not a:
            continue
        a_singular = a.rstrip("s")

        if a in norm_name or (a_singular and a_singular in norm_name):
            return True
        if norm_cat and (a in norm_cat or (a_singular and a_singular in norm_cat)):
            return True

        keywords = ALLERGEN_KEYWORDS.get(a, []) + ALLERGEN_KEYWORDS.get(a_singular, [])
        for kw in keywords:
            if kw in norm_name or kw in norm_cat:
                return True

        for ex in norm_extra:
            if a in ex or (a_singular and a_singular in ex):
                return True

    return False


def is_diet_compatible(diet_type: Optional[str], diet_tags: List[str]) -> bool:
    diet = _normalize_name(diet_type)
    if not diet or diet == "balanced":
        return True
    normalized_tags = {_normalize_name(t) for t in diet_tags}
    return diet in normalized_tags


def suggest_swaps_for_ingredient(
    conn,
    user_id: int,
    ingredient_name: str,
    category: Optional[str] = None,
) -> List[Dict[str, Any]]:
    user = get_user_by_id(conn, user_id)
    diet_type = user.get("diet_type") if user else None
    allergies = get_allergies(conn, user_id)

    norm_ing = _normalize_name(ingredient_name)
    candidates = SWAP_CATALOG.get(norm_ing, [])

    safe_swaps: List[Dict[str, Any]] = []
    for cand in candidates:
        cand_name = cand["name"]
        cand_cat = cand.get("category")
        cand_tags = cand.get("diet_tags", [])
        cand_allergens = cand.get("allergens", [])

        if is_ingredient_allergenic(cand_name, allergies, cand_cat, cand_allergens):
            continue
        if not is_diet_compatible(diet_type, cand_tags):
            continue

        safe_swaps.append(
            {
                "from_ingredient": norm_ing,
                "to_ingredient": cand_name,
                "category": cand_cat,
                "diet_compatible": True,
                "allergen_free": True,
                "nutrition_delta": dict(cand.get("nutrition_delta", {})),
            }
        )

    return safe_swaps


def _compute_updated_nutrition(
    current_nutrition: Dict[str, Any],
    servings: float,
    delta: Optional[Dict[str, Any]] = None,
) -> Dict[str, float]:
    cal = max(0.0, float(current_nutrition.get("calories", 0.0)) + float((delta or {}).get("calories", 0.0)))
    prot = max(0.0, float(current_nutrition.get("protein_g", 0.0)) + float((delta or {}).get("protein_g", 0.0)))
    carbs = max(0.0, float(current_nutrition.get("carbohydrates_g", 0.0)) + float((delta or {}).get("carbohydrates_g", 0.0)))
    fat = max(0.0, float(current_nutrition.get("fat_g", 0.0)) + float((delta or {}).get("fat_g", 0.0)))

    raw_updated = {
        "calories": cal,
        "protein_g": prot,
        "carbohydrates_g": carbs,
        "fat_g": fat,
    }

    if calculate_nutrition is not None:
        calc = calculate_nutrition(raw_updated, servings, servings)
        return {
            "calories": float(calc["calories"]),
            "protein_g": float(calc["protein_g"]),
            "carbohydrates_g": float(calc["carbohydrates_g"]),
            "fat_g": float(calc["fat_g"]),
            "status": calc.get("status", "verified"),
        }

    return {
        "calories": round(cal, 2),
        "protein_g": round(prot, 2),
        "carbohydrates_g": round(carbs, 2),
        "fat_g": round(fat, 2),
        "status": "verified",
    }


def apply_ingredient_swap(
    conn,
    user_id: int,
    recipe_id: int,
    old_ingredient_name: str,
    new_ingredient_name: str,
    new_category: Optional[str] = None,
) -> Dict[str, Any]:
    recipe = get_recipe(conn, recipe_id)
    if not recipe:
        raise ValueError(f"Recipe {recipe_id} not found")

    user = get_user_by_id(conn, user_id)
    diet_type = user.get("diet_type") if user else None
    allergies = get_allergies(conn, user_id)

    norm_old = _normalize_name(old_ingredient_name)
    norm_new = _normalize_name(new_ingredient_name)

    if not norm_new:
        raise ValueError("New ingredient name cannot be empty")

    catalog_entry = next(
        (c for c in SWAP_CATALOG.get(norm_old, []) if _normalize_name(c["name"]) == norm_new),
        None,
    )
    extra_allergens = catalog_entry.get("allergens", []) if catalog_entry else []
    inferred_cat = new_category or (catalog_entry.get("category") if catalog_entry else None)

    if is_ingredient_allergenic(norm_new, allergies, inferred_cat, extra_allergens):
        raise ValueError(f"Ingredient '{norm_new}' conflicts with user allergies: {allergies}")

    if catalog_entry and not is_diet_compatible(diet_type, catalog_entry.get("diet_tags", [])):
        raise ValueError(f"Ingredient '{norm_new}' is not compatible with diet '{diet_type}'")

    ingredients = recipe.get("ingredients", [])
    target_row = next(
        (item for item in ingredients if _normalize_name(item["name"]) == norm_old),
        None,
    )
    if not target_row:
        raise ValueError(f"Ingredient '{norm_old}' not found in recipe {recipe_id}")

    new_ing_id = get_or_create_ingredient(conn, norm_new, inferred_cat)
    old_ing_id = target_row["ingredient_id"]

    already_in_recipe = any(
        item["ingredient_id"] == new_ing_id and item["ingredient_id"] != old_ing_id
        for item in ingredients
    )
    if already_in_recipe:
        raise ValueError(f"Ingredient '{norm_new}' already exists in recipe {recipe_id}")

    if old_ing_id != new_ing_id:
        conn.execute(
            """UPDATE recipe_ingredients
               SET ingredient_id = %s
               WHERE recipe_id = %s AND ingredient_id = %s""",
            (new_ing_id, recipe_id, old_ing_id),
        )

    servings = float(recipe.get("servings") or 1)
    current_nutrition = {
        "calories": recipe.get("calories") or 0.0,
        "protein_g": recipe.get("protein_g") or 0.0,
        "carbohydrates_g": recipe.get("carbohydrates_g") or 0.0,
        "fat_g": recipe.get("fat_g") or 0.0,
    }
    delta = catalog_entry.get("nutrition_delta") if catalog_entry else None
    updated_nutrition = _compute_updated_nutrition(current_nutrition, servings, delta)

    update_recipe_servings_and_nutrition(
        conn,
        recipe_id,
        servings,
        {
            "calories": updated_nutrition["calories"],
            "protein_g": updated_nutrition["protein_g"],
            "carbohydrates_g": updated_nutrition["carbohydrates_g"],
            "fat_g": updated_nutrition["fat_g"],
        },
    )

    return {
        "success": True,
        "recipe_id": recipe_id,
        "swapped_from": norm_old,
        "swapped_to": norm_new,
        "nutrition": updated_nutrition,
    }
