import json


def validate_recipes_json(raw_response):
    if isinstance(raw_response, str):
        try:
            data = json.loads(raw_response)
        except json.JSONDecodeError:
            return {"valid": False, "error": "Invalid JSON format", "recipes": []}
    elif isinstance(raw_response, dict):
        data = raw_response
    else:
        return {"valid": False, "error": "Unsupported response type", "recipes": []}

    recipes = data.get("recipes")
    if not isinstance(recipes, list):
        return {"valid": False, "error": "Missing or invalid 'recipes' list", "recipes": []}

    valid_recipes = []
    required_keys = ["title", "ingredients", "instructions", "servings"]

    for recipe in recipes:
        if not isinstance(recipe, dict):
            continue

        if not all(key in recipe and recipe[key] for key in required_keys):
            continue

        if not isinstance(recipe["ingredients"], list) or len(recipe["ingredients"]) == 0:
            continue
        if not isinstance(recipe["instructions"], list) or len(recipe["instructions"]) == 0:
            continue

        servings = recipe["servings"]
        if not isinstance(servings, (int, float)) or servings <= 0:
            continue

        valid_recipes.append(recipe)

    if not valid_recipes:
        return {"valid": False, "error": "No complete valid recipes found", "recipes": []}

    return {"valid": True, "error": None, "recipes": valid_recipes}


def calculate_nutrition(nutrition_data, base_servings, requested_servings):
    if not isinstance(base_servings, (int, float)) or base_servings <= 0:
        raise ValueError("base_servings must be greater than 0")
    if not isinstance(requested_servings, (int, float)) or requested_servings <= 0:
        raise ValueError("requested_servings must be greater than 0")

    calories = float(nutrition_data.get("calories", -1))
    protein = float(nutrition_data.get("protein_g", -1))
    carbs = float(nutrition_data.get("carbohydrates_g", -1))
    fat = float(nutrition_data.get("fat_g", -1))

    if any(val < 0 for val in [calories, protein, carbs, fat]):
        return {
            "status": "unverified",
            "reason": "Negative nutrition values detected",
            "calories": max(0.0, calories),
            "protein_g": max(0.0, protein),
            "carbohydrates_g": max(0.0, carbs),
            "fat_g": max(0.0, fat),
        }

    scale_factor = requested_servings / base_servings
    scaled_calories = round(calories * scale_factor, 2)
    scaled_protein = round(protein * scale_factor, 2)
    scaled_carbs = round(carbs * scale_factor, 2)
    scaled_fat = round(fat * scale_factor, 2)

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