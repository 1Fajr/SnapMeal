
from ai_nutrition import calculate_nutrition


def get_recipe_details(recipe, requested_servings=None):
    """Prepare recipe details for display."""

    if not isinstance(recipe, dict):
        raise ValueError("Recipe must be a dictionary")

    required_fields = ["title", "ingredients", "instructions", "servings"]

    for field in required_fields:
        if field not in recipe:
            raise ValueError(f"Missing required field: {field}")

    base_servings = recipe["servings"]

    if requested_servings is None:
        requested_servings = base_servings

    details = {
        "recipe_id": recipe.get("recipe_id"),
        "title": recipe["title"],
        "ingredients": recipe["ingredients"],
        "instructions": recipe["instructions"],
        "prep_time_minutes": recipe.get("prep_time_minutes"),
        "servings": requested_servings,
    }

    nutrition = recipe.get("nutrition")

    if nutrition is not None:
        details["nutrition"] = calculate_nutrition(
            nutrition,
            base_servings,
            requested_servings
        )
    else:
        details["nutrition"] = None

    return details
