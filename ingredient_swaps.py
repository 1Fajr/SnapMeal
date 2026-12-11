"""
Ingredient Swaps (SDD 5.9) - Jana  ONE file: rules + service.

  Part 1  rules    : allergy / diet filtering (pure functions, no DB)
  Part 2  service  : talks to data_access.py (the only place with SQL)
                     - suggest_swaps_for_ingredient(...)
                     - apply_ingredient_swap(...)
The AI is optional and injected (ai_suggest); it is used only when an ingredient
is not in SWAP_CATALOG. Every AI suggestion goes through the same filters.
"""
from typing import Any, Callable, Dict, Iterable, List, Optional

# =====================================================================
# PART 1 - RULES
# =====================================================================
# ---- status values returned to the app -------------------------------------
STATUS_OK = "ok"
STATUS_NO_SAFE = "no_safe_alternative"
STATUS_AI_UNAVAILABLE = "ai_unavailable"

# ---- allergen keywords ------------------------------------------------------
# The SDD says "name match". A plain name match misses e.g. allergy "nuts" vs
# candidate "almond milk", so common allergens are expanded to related words.
# Extend / correct this together with Layan (allergy checklist in the profile).
ALLERGEN_KEYWORDS: Dict[str, List[str]] = {
    "dairy": ["milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "ghee", "whey", "labneh"],
    "lactose": ["milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "whey", "labneh"],
    "milk": ["milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "whey", "labneh"],
    "nuts": ["nut", "almond", "walnut", "cashew", "pistachio", "hazelnut", "pecan"],
    "tree nuts": ["nut", "almond", "walnut", "cashew", "pistachio", "hazelnut", "pecan"],
    "peanut": ["peanut"],
    "peanuts": ["peanut"],
    "gluten": ["wheat", "flour", "bread", "pasta", "barley", "rye", "semolina", "couscous", "bulgur", "oat"],
    "eggs": ["egg", "mayonnaise", "mayo"],
    "egg": ["egg", "mayonnaise", "mayo"],
    "shellfish": ["shrimp", "prawn", "crab", "lobster", "clam", "mussel", "oyster"],
    "fish": ["fish", "salmon", "tuna", "cod", "anchovy", "sardine"],
    "soy": ["soy", "tofu", "edamame", "tempeh"],
    "sesame": ["sesame", "tahini"],
}

# ---- diet rules (PLACEHOLDER until Layan fixes the allowed diet_type values) -
DIET_EXCLUDED_KEYWORDS: Dict[str, List[str]] = {
    "vegan": ["meat", "beef", "chicken", "lamb", "fish", "shrimp", "egg", "milk", "cheese",
              "butter", "cream", "yogurt", "honey", "gelatin", "ghee", "labneh"],
    "vegetarian": ["meat", "beef", "chicken", "lamb", "fish", "shrimp", "gelatin"],
    "halal": ["pork", "bacon", "ham", "lard", "wine", "beer", "alcohol", "rum"],
    "keto": ["rice", "pasta", "bread", "sugar", "potato", "flour", "oat", "corn"],
    "low_carb": ["rice", "pasta", "bread", "sugar", "potato", "flour"],
}
# Diets that the swap catalog tags explicitly (see ingredient_swaps.SWAP_CATALOG)
TAG_DIETS = {"low_carb", "vegetarian", "vegan", "keto"}


# Dairy words that stop counting when the item is a plant-based version
# ("oat milk", "coconut cream", "peanut butter" are not dairy).
DAIRY_TERMS = {"milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "ghee", "labneh"}
PLANT_QUALIFIERS = {"oat", "soy", "almond", "coconut", "rice", "cashew", "hemp", "pea",
                    "plant", "vegan", "peanut", "cocoa", "shea", "hazelnut", "seed", "sunflower"}


def normalize(name: str) -> str:
    """Same cleaning as Rana's _normalize_list: lowercase + collapse spaces."""
    return " ".join(str(name).strip().lower().split())


def normalize_diet(value) -> str:
    return normalize(value or "").replace("-", "_").replace(" ", "_")


def _singular(word: str) -> str:
    """'nuts' -> 'nut' (but not 'glass' -> 'gla')."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _candidate_name(item) -> str:
    """Accept both 'milk' and {'name': 'milk'} (ingredient format not final yet)."""
    if isinstance(item, dict):
        return normalize(item.get("name", ""))
    return normalize(item)


def _blocked_terms_for_allergies(allergies: Iterable[str]) -> List[str]:
    terms: List[str] = []
    for allergy in allergies or []:
        a = normalize(allergy)
        if not a:
            continue
        terms.append(a)
        terms.append(_singular(a))
        terms.extend(ALLERGEN_KEYWORDS.get(a, []))
        terms.extend(ALLERGEN_KEYWORDS.get(_singular(a), []))
    return terms


def _hits(name: str, terms: Iterable[str]) -> bool:
    """True if any blocked term appears in name, ignoring dairy words in plant-based items."""
    plant_based = bool(set(name.split()) & PLANT_QUALIFIERS)
    for term in terms:
        if term in DAIRY_TERMS and plant_based:
            continue
        if term in name:
            return True
    return False


def matches_allergy(ingredient: str, allergies: Iterable[str],
                    category: Optional[str] = None,
                    allergen_tags: Optional[Iterable[str]] = None) -> bool:
    """True if the ingredient is unsafe for the user's allergies.

    Checks (1) the name against allergen keywords, (2) the category, and
    (3) explicit allergen tags (catalog entries carry them, e.g. ["gluten", "oats"]).
    Substring matching is intentional: a false 'unsafe' (e.g. nutmeg vs 'nuts')
    only hides a substitute, while a missed allergen could hurt the user.
    """
    allergies = [a for a in (allergies or []) if normalize(a)]
    name = normalize(ingredient)
    if _hits(name, _blocked_terms_for_allergies(allergies)):
        return True
    allergy_set = {_singular(normalize(a)) for a in allergies}
    if category and _singular(normalize(category).replace("_", " ")) in allergy_set:
        return True
    tags = {_singular(normalize(t)) for t in (allergen_tags or [])}
    return bool(allergy_set & tags)


def violates_diet(ingredient: str, diet_type: Optional[str]) -> bool:
    d = normalize_diet(diet_type)
    if not d:
        return False
    return _hits(normalize(ingredient), DIET_EXCLUDED_KEYWORDS.get(d, []))


def diet_ok(diet_type: Optional[str], diet_tags: Optional[Iterable[str]], ingredient: str) -> bool:
    """Diet check that never blocks everything just because a diet name is unknown.

    - no diet / 'balanced' -> allowed
    - keyword rules always apply (e.g. vegan blocks 'cheese', halal blocks 'pork')
    - for diets the catalog tags explicitly (vegan, vegetarian, keto, low_carb) a catalog
      entry must also carry the tag; AI candidates have no tags, so only keywords apply.
    """
    d = normalize_diet(diet_type)
    if not d or d == "balanced":
        return True
    if violates_diet(ingredient, d):
        return False
    if d in TAG_DIETS and diet_tags is not None:
        return d in {normalize_diet(t) for t in diet_tags}
    return True


def get_safe_alternatives(
    ingredient: str,
    category: Optional[str],
    allergies: Iterable[str],
    diet_type: Optional[str],
    ai_suggest: Callable[[str, Optional[str]], List],
    recipe_ingredients: Optional[Iterable] = None,
    limit: int = 5,
) -> Dict:
    """Return {'status': ..., 'alternatives': [...], 'message': str}."""
    original = normalize(ingredient)
    if not original:
        raise ValueError("ingredient must not be empty")

    try:
        candidates = ai_suggest(original, category)
    except Exception:  # AI down / timeout (SDD 5.6 step 6)
        return {"status": STATUS_AI_UNAVAILABLE, "alternatives": [],
                "message": "AI service unavailable. Please retry."}

    if not isinstance(candidates, list):
        candidates = []

    already_in_recipe = {_candidate_name(i) for i in (recipe_ingredients or [])}
    seen, safe = set(), []
    for item in candidates:
        name = _candidate_name(item)
        if not name or name in seen:
            continue
        seen.add(name)
        if name == original or name in already_in_recipe:
            continue
        if matches_allergy(name, allergies) or violates_diet(name, diet_type):
            continue
        safe.append(name)
        if len(safe) >= limit:
            break

    if not safe:
        return {"status": STATUS_NO_SAFE, "alternatives": [],
                "message": "No safe substitute was found."}
    return {"status": STATUS_OK, "alternatives": safe, "message": ""}


# =====================================================================
# PART 2 - SERVICE (database + nutrition)
# =====================================================================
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
    from database.data_access import replace_recipe_ingredient
except ImportError:
    try:
        from data_access import replace_recipe_ingredient
    except ImportError:
        replace_recipe_ingredient = None

try:
    from ai_nutrition import calculate_nutrition
except ImportError:
    calculate_nutrition = None

STATUS_NOT_IN_CATALOG = "not_in_catalog"

# NOTE: nutrition_delta values are rough estimates for a typical amount, not exact
# values. Mention this as a limitation in the test report.
# Removed: peanut butter -> almond milk (not a real substitute).
SWAP_CATALOG: Dict[str, List[Dict[str, Any]]] = {
    "milk": [
        {"name": "almond milk", "category": "plant_milk",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan"],
         "allergens": ["nuts", "tree nuts", "almond"],
         "nutrition_delta": {"calories": -15, "protein_g": -2.0, "carbohydrates_g": -3.0, "fat_g": -0.5}},
        {"name": "oat milk", "category": "plant_milk",
         "diet_tags": ["balanced", "vegetarian", "vegan"],
         "allergens": ["gluten", "oats"],
         "nutrition_delta": {"calories": 5, "protein_g": -1.5, "carbohydrates_g": 4.0, "fat_g": -1.0}},
    ],
    "cheese": [
        {"name": "spinach", "category": "vegetable",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
         "allergens": [],
         "nutrition_delta": {"calories": -80, "protein_g": -4.0, "carbohydrates_g": -2.0, "fat_g": -6.5}},
        {"name": "tofu", "category": "legume",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
         "allergens": ["soy"],
         "nutrition_delta": {"calories": -45, "protein_g": 1.0, "carbohydrates_g": -1.0, "fat_g": -4.5}},
    ],
    "pasta": [
        {"name": "lentils", "category": "legume",
         "diet_tags": ["balanced", "vegetarian", "vegan"],
         "allergens": ["legumes"],
         "nutrition_delta": {"calories": -20, "protein_g": 4.0, "carbohydrates_g": -6.0, "fat_g": -0.5}},
        {"name": "spinach", "category": "vegetable",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
         "allergens": [],
         "nutrition_delta": {"calories": -110, "protein_g": -2.0, "carbohydrates_g": -22.0, "fat_g": -0.5}},
    ],
    "rice": [
        {"name": "lentils", "category": "legume",
         "diet_tags": ["balanced", "vegetarian", "vegan"],
         "allergens": ["legumes"],
         "nutrition_delta": {"calories": -10, "protein_g": 3.5, "carbohydrates_g": -5.0, "fat_g": -0.3}},
        {"name": "spinach", "category": "vegetable",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
         "allergens": [],
         "nutrition_delta": {"calories": -100, "protein_g": -1.5, "carbohydrates_g": -20.0, "fat_g": -0.3}},
    ],
    "peanut butter": [
        {"name": "olive oil", "category": "oil",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
         "allergens": [],
         "nutrition_delta": {"calories": 20, "protein_g": -4.0, "carbohydrates_g": -3.0, "fat_g": 5.5}},
    ],
    "egg": [
        {"name": "tofu", "category": "legume",
         "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
         "allergens": ["soy"],
         "nutrition_delta": {"calories": -10, "protein_g": 1.0, "carbohydrates_g": 0.5, "fat_g": -1.5}},
        {"name": "lentils", "category": "legume",
         "diet_tags": ["balanced", "vegetarian", "vegan"],
         "allergens": ["legumes"],
         "nutrition_delta": {"calories": 15, "protein_g": 2.5, "carbohydrates_g": 4.0, "fat_g": -3.5}},
    ],
    "chicken breast": [
        {"name": "salmon", "category": "fish",
         "diet_tags": ["balanced", "low_carb", "keto"],
         "allergens": ["fish"],
         "nutrition_delta": {"calories": 40, "protein_g": -4.0, "carbohydrates_g": 0.0, "fat_g": 6.0}},
        {"name": "lentils", "category": "legume",
         "diet_tags": ["balanced", "vegetarian", "vegan"],
         "allergens": ["legumes"],
         "nutrition_delta": {"calories": -30, "protein_g": -8.0, "carbohydrates_g": 12.0, "fat_g": -2.0}},
    ],
}


def _names(items) -> set:
    out = set()
    for i in items or []:
        out.add(normalize(i.get("name", "")) if isinstance(i, dict) else normalize(i))
    out.discard("")
    return out


def _load_user(conn, user_id):
    """Fail closed: never continue without the user's allergies/diet."""
    user = get_user_by_id(conn, user_id)
    if not user:
        raise ValueError(f"User {user_id} not found")
    return user.get("diet_type"), get_allergies(conn, user_id)


# --------------------------------------------------------------------------
def suggest_swaps_for_ingredient(
    conn,
    user_id: int,
    ingredient_name: str,
    category: Optional[str] = None,
    ai_suggest: Optional[Callable[[str, Optional[str]], List]] = None,
    recipe_ingredients: Optional[List] = None,
) -> Dict[str, Any]:
    """Return {'status', 'swaps': [...], 'message'}; status tells the app what to show."""
    diet_type, allergies = _load_user(conn, user_id)
    return suggest_swaps(ingredient_name, allergies, diet_type, category,
                         ai_suggest, recipe_ingredients)


def suggest_swaps(
    ingredient_name: str,
    allergies: Iterable[str],
    diet_type: Optional[str],
    category: Optional[str] = None,
    ai_suggest: Optional[Callable[[str, Optional[str]], List]] = None,
    recipe_ingredients: Optional[List] = None,
) -> Dict[str, Any]:
    """Same as suggest_swaps_for_ingredient, but takes the allergies and diet type
    directly (no database), so the app can use the values from its profile panel."""
    allergies = list(allergies or [])
    norm_ing = normalize(ingredient_name)
    if not norm_ing:
        raise ValueError("Ingredient name cannot be empty")
    in_recipe = _names(recipe_ingredients)

    candidates = SWAP_CATALOG.get(norm_ing)
    if candidates:
        swaps = []
        for cand in candidates:
            name = normalize(cand["name"])
            if name in in_recipe:
                continue
            if matches_allergy(name, allergies, cand.get("category"), cand.get("allergens")):
                continue
            if not diet_ok(diet_type, cand.get("diet_tags", []), name):
                continue
            swaps.append({
                "from_ingredient": norm_ing,
                "to_ingredient": name,
                "category": cand.get("category"),
                "diet_compatible": True,
                "allergen_free": True,
                "nutrition_delta": dict(cand.get("nutrition_delta", {})),
                "source": "catalog",
            })
        if swaps:
            return {"status": STATUS_OK, "swaps": swaps, "message": ""}
        return {"status": STATUS_NO_SAFE, "swaps": [], "message": "No safe substitute was found."}

    if ai_suggest is None:
        return {"status": STATUS_NOT_IN_CATALOG, "swaps": [],
                "message": "No known substitutes for this ingredient."}

    res = get_safe_alternatives(norm_ing, category, allergies, diet_type, ai_suggest, in_recipe)
    swaps = [{
        "from_ingredient": norm_ing, "to_ingredient": n, "category": None,
        "diet_compatible": True, "allergen_free": True,
        "nutrition_delta": None,  # unknown: nutrition is not adjusted for AI swaps
        "source": "ai",
    } for n in res["alternatives"]]
    return {"status": res["status"], "swaps": swaps, "message": res["message"]}


def _compute_updated_nutrition(current_nutrition, servings, delta=None) -> Dict[str, float]:
    def val(key):
        return max(0.0, float(current_nutrition.get(key) or 0.0) + float((delta or {}).get(key, 0.0)))

    raw = {"calories": val("calories"), "protein_g": val("protein_g"),
           "carbohydrates_g": val("carbohydrates_g"), "fat_g": val("fat_g")}

    if calculate_nutrition is not None:
        calc = calculate_nutrition(raw, servings, servings)
        return {
            "calories": float(calc["calories"]),
            "protein_g": float(calc["protein_g"]),
            "carbohydrates_g": float(calc["carbohydrates_g"]),
            "fat_g": float(calc["fat_g"]),
            "status": calc.get("status", "verified"),
        }
    return {**{k: round(v, 2) for k, v in raw.items()}, "status": "verified"}


def _replace_ingredient(conn, recipe_id, old_id, new_id):
    if replace_recipe_ingredient is not None:
        return replace_recipe_ingredient(conn, recipe_id, old_id, new_id)
    # TEMPORARY fallback until the DAL function exists (SQL belongs in data_access.py)
    conn.execute(
        "UPDATE recipe_ingredients SET ingredient_id = %s WHERE recipe_id = %s AND ingredient_id = %s",
        (new_id, recipe_id, old_id),
    )


def apply_ingredient_swap(
    conn,
    user_id: int,
    recipe_id: int,
    old_ingredient_name: str,
    new_ingredient_name: str,
    new_category: Optional[str] = None,
) -> Dict[str, Any]:
    """Apply a swap. Call inside `with get_connection() as conn:` so it is one transaction."""
    recipe = get_recipe(conn, recipe_id)
    if not recipe:
        raise ValueError(f"Recipe {recipe_id} not found")
    if recipe.get("created_for_user_id") != user_id:
        raise PermissionError("This recipe does not belong to the user")

    diet_type, allergies = _load_user(conn, user_id)

    norm_old = normalize(old_ingredient_name)
    norm_new = normalize(new_ingredient_name)
    if not norm_new:
        raise ValueError("New ingredient name cannot be empty")

    entry = next((c for c in SWAP_CATALOG.get(norm_old, []) if normalize(c["name"]) == norm_new), None)
    inferred_cat = new_category or (entry.get("category") if entry else None)
    tags = entry.get("allergens", []) if entry else None

    if matches_allergy(norm_new, allergies, inferred_cat, tags):
        raise ValueError(f"Ingredient '{norm_new}' conflicts with user allergies: {allergies}")
    # diet is checked for catalog AND custom swaps (the old code skipped custom ones)
    if not diet_ok(diet_type, entry.get("diet_tags", []) if entry else None, norm_new):
        raise ValueError(f"Ingredient '{norm_new}' is not compatible with diet '{diet_type}'")

    ingredients = recipe.get("ingredients", [])
    target = next((i for i in ingredients if normalize(i["name"]) == norm_old), None)
    if not target:
        raise ValueError(f"Ingredient '{norm_old}' not found in recipe {recipe_id}")

    new_id = get_or_create_ingredient(conn, norm_new, inferred_cat)
    old_id = target["ingredient_id"]

    if any(i["ingredient_id"] == new_id and i["ingredient_id"] != old_id for i in ingredients):
        raise ValueError(f"Ingredient '{norm_new}' already exists in recipe {recipe_id}")

    if old_id != new_id:
        _replace_ingredient(conn, recipe_id, old_id, new_id)

    servings = float(recipe.get("servings") or 1)
    current = {k: recipe.get(k) for k in ("calories", "protein_g", "carbohydrates_g", "fat_g")}
    delta = entry.get("nutrition_delta") if entry else None

    if delta is None:
        # custom / AI swap: we do not know the nutrition change, so we do not invent one
        nutrition = {**{k: float(v or 0.0) for k, v in current.items()}, "status": "unchanged"}
        nutrition_updated = False
    else:
        nutrition = _compute_updated_nutrition(current, servings, delta)
        update_recipe_servings_and_nutrition(
            conn, recipe_id, servings,
            {k: nutrition[k] for k in ("calories", "protein_g", "carbohydrates_g", "fat_g")},
        )
        nutrition_updated = True

    return {
        "success": True,
        "recipe_id": recipe_id,
        "swapped_from": norm_old,
        "swapped_to": norm_new,
        "nutrition": nutrition,
        "nutrition_updated": nutrition_updated,
    }
