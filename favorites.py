
from database.data_access import (
    save_recipe,
    unsave_recipe,
    get_saved_recipes,
    add_meal_history,
    get_meal_history,
)


def add_to_favorites(conn, user_id, recipe_id):
    """Save a recipe to the user's favorites."""
    save_recipe(conn, user_id, recipe_id)
    return {"success": True, "message": "Recipe saved to favorites"}


def remove_from_favorites(conn, user_id, recipe_id):
    """Remove a recipe from the user's favorites."""
    unsave_recipe(conn, user_id, recipe_id)
    return {"success": True, "message": "Recipe removed from favorites"}


def list_favorites(conn, user_id):
    """Return all saved recipes for a user."""
    return get_saved_recipes(conn, user_id)


def record_meal(conn, user_id, recipe_id):
    """Add a recipe to the user's meal history."""
    history_id = add_meal_history(conn, user_id, recipe_id)
    return {"success": True, "history_id": history_id}


def list_meal_history(conn, user_id, limit=50):
    """Return a user's recent meal history."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ValueError("limit must be a positive integer")

    return get_meal_history(conn, user_id, limit)
