import json
import os
import re
from typing import Any, Dict, List, Optional
from urllib import request

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user

router = APIRouter(prefix="/ai-nutrition", tags=["AI & Nutrition"])

INGREDIENT_GROUPS: Dict[str, List[str]] = {
    "fish": [
        "fish", "salmon", "hammour", "tuna", "cod", "tilapia", "shrimp", "prawn", "seafood",
        "سمك", "سلمون", "هامور", "تونة", "روبيان", "جمبري", "بحري",
    ],
    "chicken": [
        "chicken", "poultry", "turkey", "wing", "wings", "breast", "thigh",
        "دجاج", "فراخ", "ديك رومي", "صدر دجاج",
    ],
    "beef": [
        "beef", "steak", "meat", "lamb", "mutton", "mince", "ground beef",
        "لحم", "لحمة", "بقري", "غنم", "ستيك",
    ],
    "egg": [
        "egg", "eggs", "yolk", "white",
        "بيض", "بيضة",
    ],
    "flour": [
        "flour", "dough", "wheat flour",
        "طحين", "دقيق", "عجين",
    ],
    "rice": [
        "rice", "basmati", "brown rice",
        "أرز", "رز",
    ],
    "tomato": [
        "tomato", "tomatoes", "cherry tomato",
        "طماطم", "بندورة",
    ],
    "potato": [
        "potato", "potatoes", "sweet potato",
        "بطاطس", "بطاطا",
    ],
    "oat": [
        "oat", "oats", "rolled oats",
        "شوفان",
    ],
    "lentil": [
        "lentil", "lentils",
        "عدس",
    ],
    "chickpea": [
        "chickpea", "chickpeas",
        "حمص",
    ],
    "vegetable": [
        "vegetable", "vegetables", "veggies", "spinach", "broccoli", "carrot", "carrots",
        "zucchini", "cucumber", "pepper", "bell pepper", "onion", "garlic", "lettuce", "avocado",
        "خضار", "خضروات", "سبانخ", "بروكلي", "جزر", "كوسة", "خيار", "فلفل", "بصل", "ثوم", "أفوكادو",
    ],
}

CURATED_RECIPES: List[Dict[str, Any]] = [
    {
        "title": "Grilled Lemon Herb Salmon with Greens",
        "servings": 1,
        "ingredients": ["salmon", "lemon juice", "garlic", "olive oil", "spinach"],
        "instructions": [
            "Season salmon with olive oil, garlic, and lemon juice.",
            "Grill or pan-sear over medium heat until flaky and cooked through.",
            "Serve alongside lightly sautéed spinach.",
        ],
        "nutrition": {
            "calories": 420.0,
            "protein_g": 38.0,
            "carbohydrates_g": 8.0,
            "fat_g": 26.0,
        },
    },
    {
        "title": "Oven-Baked Fish Fillet with Garlic & Herbs",
        "servings": 1,
        "ingredients": ["fish", "olive oil", "garlic", "lemon", "parsley"],
        "instructions": [
            "Place fish fillets in a baking dish and drizzle with olive oil and lemon.",
            "Top with minced garlic and chopped parsley.",
            "Bake at 190C for 14 to 16 minutes until tender and flaky.",
        ],
        "nutrition": {
            "calories": 380.0,
            "protein_g": 36.0,
            "carbohydrates_g": 4.0,
            "fat_g": 24.0,
        },
    },
    {
        "title": "Herb-Roasted Chicken & Vegetable Skillet",
        "servings": 1,
        "ingredients": ["chicken breast", "olive oil", "garlic", "tomatoes", "bell pepper"],
        "instructions": [
            "Cut chicken and vegetables into bite-sized pieces.",
            "Sear chicken with olive oil and garlic until golden.",
            "Add tomatoes and bell pepper and cook until tender.",
        ],
        "nutrition": {
            "calories": 404.0,
            "protein_g": 40.0,
            "carbohydrates_g": 16.0,
            "fat_g": 20.0,
        },
    },
    {
        "title": "Spiced Chicken & Rice Bowl",
        "servings": 1,
        "ingredients": ["chicken", "rice", "onion", "cumin", "olive oil"],
        "instructions": [
            "Sauté chopped onion and cumin in olive oil until fragrant.",
            "Add chicken pieces and cook until browned and cooked through.",
            "Serve warm over steamed rice.",
        ],
        "nutrition": {
            "calories": 459.0,
            "protein_g": 37.0,
            "carbohydrates_g": 44.0,
            "fat_g": 15.0,
        },
    },
    {
        "title": "Fluffy Egg & Flour Pancakes",
        "servings": 1,
        "ingredients": ["flour", "eggs", "milk", "olive oil", "honey"],
        "instructions": [
            "Whisk flour, egg, and milk into a smooth batter.",
            "Cook on a lightly oiled skillet until golden on both sides.",
            "Serve warm with a light drizzle of honey.",
        ],
        "nutrition": {
            "calories": 374.0,
            "protein_g": 16.0,
            "carbohydrates_g": 46.0,
            "fat_g": 14.0,
        },
    },
    {
        "title": "Savory Herb Egg & Flour Crepes",
        "servings": 1,
        "ingredients": ["flour", "eggs", "milk", "parsley", "olive oil"],
        "instructions": [
            "Blend flour, egg, milk, and chopped parsley into a thin batter.",
            "Pour a thin layer into a warm pan and cook briefly per side.",
            "Fold and serve warm.",
        ],
        "nutrition": {
            "calories": 342.0,
            "protein_g": 18.0,
            "carbohydrates_g": 36.0,
            "fat_g": 14.0,
        },
    },
    {
        "title": "Crispy Egg & Flour Vegetable Fritters",
        "servings": 1,
        "ingredients": ["flour", "eggs", "zucchini", "carrot", "olive oil"],
        "instructions": [
            "Grate zucchini and carrot and mix with flour, egg, and seasoning.",
            "Drop spoonfuls into warm olive oil and flatten slightly.",
            "Fry until golden and crisp on each side.",
        ],
        "nutrition": {
            "calories": 356.0,
            "protein_g": 15.0,
            "carbohydrates_g": 38.0,
            "fat_g": 16.0,
        },
    },
    {
        "title": "Mediterranean Chickpea & Tomato Bowl",
        "servings": 1,
        "ingredients": ["chickpeas", "tomatoes", "cucumber", "olive oil", "lemon juice"],
        "instructions": [
            "Combine rinsed chickpeas with diced tomatoes and cucumber.",
            "Whisk olive oil, lemon juice, and black pepper into a light dressing.",
            "Toss together and serve fresh.",
        ],
        "nutrition": {
            "calories": 366.0,
            "protein_g": 16.0,
            "carbohydrates_g": 44.0,
            "fat_g": 14.0,
        },
    },
]


def validate_recipes_json(raw_response):
    # Parse JSON string if needed or accept a pre-parsed dictionary
    if isinstance(raw_response, str):
        try:
            data = json.loads(raw_response)
        except json.JSONDecodeError:
            return {"valid": False, "error": "Invalid JSON format", "recipes": []}
    elif isinstance(raw_response, dict):
        data = raw_response
    else:
        return {"valid": False, "error": "Unsupported response type", "recipes": []}

    # Ensure top-level 'recipes' list exists
    recipes = data.get("recipes")
    if not isinstance(recipes, list):
        return {"valid": False, "error": "Missing or invalid 'recipes' list", "recipes": []}

    valid_recipes = []
    required_keys = ["title", "ingredients", "instructions", "servings"]

    for recipe in recipes:
        if not isinstance(recipe, dict):
            continue

        # Check required fields are present and non-empty
        if not all(key in recipe and recipe[key] for key in required_keys):
            continue

        # Validate non-empty ingredient and instruction lists
        if not isinstance(recipe["ingredients"], list) or len(recipe["ingredients"]) == 0:
            continue
        if not isinstance(recipe["instructions"], list) or len(recipe["instructions"]) == 0:
            continue

        # Validate positive serving count
        servings = recipe["servings"]
        if not isinstance(servings, (int, float)) or servings <= 0:
            continue

        valid_recipes.append(recipe)

    if not valid_recipes:
        return {"valid": False, "error": "No complete valid recipes found", "recipes": []}

    return {"valid": True, "error": None, "recipes": valid_recipes}


def calculate_nutrition(nutrition_data, base_servings, requested_servings):
    # Validate positive serving counts
    if not isinstance(base_servings, (int, float)) or base_servings <= 0:
        raise ValueError("base_servings must be greater than 0")
    if not isinstance(requested_servings, (int, float)) or requested_servings <= 0:
        raise ValueError("requested_servings must be greater than 0")

    calories = float(nutrition_data.get("calories", -1))
    protein = float(nutrition_data.get("protein_g", -1))
    carbs = float(nutrition_data.get("carbohydrates_g", -1))
    fat = float(nutrition_data.get("fat_g", -1))

    # Flag negative values as unverified
    if any(val < 0 for val in [calories, protein, carbs, fat]):
        return {
            "status": "unverified",
            "reason": "Negative nutrition values detected",
            "calories": max(0.0, calories),
            "protein_g": max(0.0, protein),
            "carbohydrates_g": max(0.0, carbs),
            "fat_g": max(0.0, fat),
        }

    # Scale nutrition values by requested servings
    scale_factor = requested_servings / base_servings
    scaled_calories = round(calories * scale_factor, 2)
    scaled_protein = round(protein * scale_factor, 2)
    scaled_carbs = round(carbs * scale_factor, 2)
    scaled_fat = round(fat * scale_factor, 2)

    # Check consistency between calories and macros (4*P + 4*C + 9*F)
    expected_from_macros = (4 * scaled_protein) + (4 * scaled_carbs) + (9 * scaled_fat)
    if scaled_calories == 0 and expected_from_macros > 0:
        status = "unverified"
    elif expected_from_macros > 0 and abs(scaled_calories - expected_from_macros) > max(60.0, 0.35 * expected_from_macros):
        status = "unverified"
    else:
        status = "verified"

    return {
        "status": status,
        "servings": requested_servings,
        "calories": scaled_calories,
        "protein_g": scaled_protein,
        "carbohydrates_g": scaled_carbs,
        "fat_g": scaled_fat,
    }


def build_recipe_prompt(ingredients, diet_type=None, allergies=None, macro_goals=None, servings=1):
    # Normalize confirmed ingredients and user dietary constraints into a structured payload
    clean_ingredients = [str(item).strip() for item in (ingredients or []) if str(item).strip()]
    clean_allergies = [str(item).strip() for item in (allergies or []) if str(item).strip()]
    goals = macro_goals or {}

    return {
        "ingredients": clean_ingredients,
        "diet_type": diet_type,
        "allergies": clean_allergies,
        "macro_goals": {
            "calories": goals.get("calories"),
            "protein_g": goals.get("protein_g"),
            "carbohydrates_g": goals.get("carbohydrates_g"),
            "fat_g": goals.get("fat_g"),
        },
        "servings": servings,
    }


def generate_recipes(
    ingredients,
    diet_type=None,
    allergies=None,
    macro_goals=None,
    servings=1,
    ai_provider=None,
    timeout_seconds=15,
):
    # Validate and build payload from confirmed ingredients and dietary constraints
    prompt_payload = build_recipe_prompt(
        ingredients=ingredients,
        diet_type=diet_type,
        allergies=allergies,
        macro_goals=macro_goals,
        servings=servings,
    )
    if not prompt_payload["ingredients"]:
        return {
            "ok": False,
            "error_type": "invalid_input",
            "message": "At least one confirmed ingredient is required",
            "recipes": [],
        }

    # Ensure a callable AI provider is available
    if not callable(ai_provider):
        return {
            "ok": False,
            "error_type": "ai_unavailable",
            "message": "AI recipe provider is unavailable",
            "recipes": [],
        }

    # Call AI provider and handle timeout or service failures safely (TC-12)
    try:
        raw_ai_output = ai_provider(prompt_payload, timeout=timeout_seconds)
    except TimeoutError:
        return {
            "ok": False,
            "error_type": "timeout",
            "message": f"AI service timed out after {timeout_seconds}s",
            "recipes": [],
        }
    except Exception as exc:
        return {
            "ok": False,
            "error_type": "ai_error",
            "message": f"AI service error: {exc}",
            "recipes": [],
        }

    # Validate AI recipe response schema (TC-09)
    validation = validate_recipes_json(raw_ai_output)
    if not validation["valid"]:
        return {
            "ok": False,
            "error_type": "invalid_ai_response",
            "message": validation["error"],
            "recipes": [],
        }

    # Calculate and attach scaled nutrition data for each valid recipe
    enriched_recipes = []
    for recipe in validation["recipes"]:
        base_servings = recipe.get("servings", 1)
        raw_nutrition = recipe.get("nutrition") or {}
        nutrition_summary = calculate_nutrition(
            nutrition_data=raw_nutrition,
            base_servings=base_servings,
            requested_servings=servings,
        )
        enriched_recipe = dict(recipe)
        enriched_recipe["servings"] = servings
        enriched_recipe["nutrition"] = nutrition_summary
        enriched_recipes.append(enriched_recipe)

    return {
        "ok": True,
        "error_type": None,
        "message": "Recipes generated successfully",
        "recipes": enriched_recipes,
    }


class RecipeGenerateRequest(BaseModel):
    ingredients: List[str] = Field(..., min_length=1)
    diet_type: Optional[str] = None
    allergies: List[str] = Field(default_factory=list)
    macro_goals: Optional[Dict[str, Any]] = None
    servings: float = Field(default=1, gt=0)
    timeout_seconds: float = Field(default=15, gt=0)


class NutritionCalculateRequest(BaseModel):
    calories: float
    protein_g: float
    carbohydrates_g: float
    fat_g: float
    base_servings: float = Field(..., gt=0)
    requested_servings: float = Field(..., gt=0)


def _clean_camera_ingredient(raw: str) -> str:
    text = re.sub(r"\s+", " ", str(raw).strip())
    text = re.sub(r"^(fresh|raw|organic|sliced|diced|chopped|frozen)\s+", "", text, flags=re.IGNORECASE)
    return text.strip()


def _expand_terms(raw_ingredients: List[str]) -> List[str]:
    terms: List[str] = []
    for item in raw_ingredients:
        cleaned = _clean_camera_ingredient(item).lower()
        if not cleaned:
            continue
        if cleaned not in terms:
            terms.append(cleaned)
        for group in INGREDIENT_GROUPS.values():
            if any(g in cleaned or cleaned in g for g in group):
                for g in group:
                    if g not in terms:
                        terms.append(g)
    return terms


def _matches_allergies(recipe: Dict[str, Any], allergies: List[str]) -> bool:
    if not allergies:
        return True
    blob = (
        recipe.get("title", "")
        + " "
        + " ".join(recipe.get("ingredients", []))
        + " "
        + " ".join(recipe.get("instructions", []))
    ).lower()
    for allergen in allergies:
        for term in _expand_terms([allergen]):
            if term and re.search(rf"\b{re.escape(term)}\b", blob):
                return False
    return True


def _build_camera_recipes(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_items = [str(i).strip() for i in payload.get("ingredients", []) if str(i).strip()]
    cleaned_items = [_clean_camera_ingredient(i) for i in raw_items if _clean_camera_ingredient(i)]
    allergies = [str(a).strip() for a in (payload.get("allergies") or []) if str(a).strip()]
    expanded = _expand_terms(cleaned_items)

    primary = cleaned_items[0] if cleaned_items else "fresh ingredient"
    secondary = cleaned_items[1] if len(cleaned_items) > 1 else "olive oil"

    generated: List[Dict[str, Any]] = []
    seen_titles = set()

    # Realistic 1-serving macro-consistent templates (4*P + 4*C + 9*F ~ calories)
    tailored_templates = [
        (
            f"Pan-Seared {primary.title()} & {secondary.title()} Bowl",
            [primary, secondary, "garlic", "olive oil", "black pepper"],
            [
                f"Prep {primary} and {secondary} into clean, even pieces.",
                f"Sear {primary} in olive oil with garlic until cooked through.",
                f"Toss in {secondary} and black pepper, then serve warm.",
            ],
            {"calories": 388.0, "protein_g": 28.0, "carbohydrates_g": 24.0, "fat_g": 20.0},
        ),
        (
            f"Herb-Baked {primary.title()} with {secondary.title()}",
            [primary, secondary, "olive oil", "lemon juice", "oregano"],
            [
                f"Arrange {primary} and {secondary} in a baking dish.",
                "Drizzle with olive oil and lemon juice, then sprinkle with oregano.",
                "Bake until tender and lightly browned, then serve.",
            ],
            {"calories": 363.0, "protein_g": 26.0, "carbohydrates_g": 22.0, "fat_g": 19.0},
        ),
    ]

    for title, ing_list, steps, nutr in tailored_templates:
        candidate = {
            "title": title,
            "servings": 1,
            "ingredients": ing_list,
            "instructions": steps,
            "nutrition": dict(nutr),
        }
        if _matches_allergies(candidate, allergies) and title not in seen_titles:
            generated.append(candidate)
            seen_titles.add(title)

    for item in CURATED_RECIPES:
        if not _matches_allergies(item, allergies):
            continue
        blob = (item["title"] + " " + " ".join(item["ingredients"])).lower()
        if any(term in blob for term in expanded) and item["title"] not in seen_titles:
            copy_item = dict(item)
            copy_item["servings"] = 1
            generated.append(copy_item)
            seen_titles.add(item["title"])

    for item in CURATED_RECIPES:
        if len(generated) >= 4:
            break
        if _matches_allergies(item, allergies) and item["title"] not in seen_titles:
            copy_item = dict(item)
            copy_item["servings"] = 1
            generated.append(copy_item)
            seen_titles.add(item["title"])

    return {"recipes": generated[:4]}


def _default_ai_provider(payload: Dict[str, Any], timeout: float = 15) -> Dict[str, Any]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if api_key:
        try:
            body = json.dumps(
                {
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {
                            "role": "system",
                            "content": "Return a JSON object with a 'recipes' list containing title, servings, ingredients, instructions, and nutrition (calories, protein_g, carbohydrates_g, fat_g).",
                        },
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                }
            ).encode("utf-8")
            req = request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return json.loads(data["choices"][0]["message"]["content"])
        except Exception:
            pass

    return _build_camera_recipes(payload)


@router.post("/recipes/generate")
def generate_recipes_endpoint(req: RecipeGenerateRequest, user=Depends(get_current_user)):
    result = generate_recipes(
        ingredients=req.ingredients,
        diet_type=req.diet_type,
        allergies=req.allergies,
        macro_goals=req.macro_goals,
        servings=req.servings,
        ai_provider=_default_ai_provider,
        timeout_seconds=req.timeout_seconds,
    )
    if not result["ok"]:
        status_code = 504 if result["error_type"] == "timeout" else 400
        raise HTTPException(status_code=status_code, detail=result)
    return result


@router.post("/nutrition/calculate")
def calculate_nutrition_endpoint(req: NutritionCalculateRequest, user=Depends(get_current_user)):
    nutrition_payload = {
        "calories": req.calories,
        "protein_g": req.protein_g,
        "carbohydrates_g": req.carbohydrates_g,
        "fat_g": req.fat_g,
    }
    return calculate_nutrition(
        nutrition_data=nutrition_payload,
        base_servings=req.base_servings,
        requested_servings=req.requested_servings,
    )