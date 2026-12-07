import json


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