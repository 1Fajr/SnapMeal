
from fastapi import APIRouter, Depends, HTTPException, Query

from auth import get_current_user
from database.data_access import get_connection, get_recipe
from recipe_details import get_recipe_details
from favorites import (
    add_to_favorites,
    remove_from_favorites,
    list_favorites,
    list_meal_history,
)

router = APIRouter(tags=["Recipes & Favorites"])


@router.get("/recipes/{recipe_id}")
def recipe_details(
    recipe_id: int,
    servings: float | None = Query(default=None, gt=0),
    user=Depends(get_current_user),
):
    with get_connection() as conn:
        recipe = get_recipe(conn, recipe_id)

        if recipe is None:
            raise HTTPException(404, "Recipe not found")

        owner = recipe.get("created_for_user_id")
        if owner is not None and owner != user["user_id"]:
            raise HTTPException(404, "Recipe not found")

        data = dict(recipe)

    data["nutrition"] = {
        "calories": data.get("calories"),
        "protein_g": data.get("protein_g"),
        "carbohydrates_g": data.get("carbohydrates_g"),
        "fat_g": data.get("fat_g"),
    }

    if any(value is None for value in data["nutrition"].values()):
        data["nutrition"] = None

    return get_recipe_details(data, servings)


@router.post("/favorites/{recipe_id}")
def save_favorite(
    recipe_id: int,
    user=Depends(get_current_user),
):
    with get_connection() as conn:
        recipe = get_recipe(conn, recipe_id)

        if recipe is None:
            raise HTTPException(404, "Recipe not found")

        owner = recipe.get("created_for_user_id")
        if owner is not None and owner != user["user_id"]:
            raise HTTPException(404, "Recipe not found")

        return add_to_favorites(
            conn, user["user_id"], recipe_id
        )


@router.delete("/favorites/{recipe_id}")
def delete_favorite(
    recipe_id: int,
    user=Depends(get_current_user),
):
    with get_connection() as conn:
        return remove_from_favorites(
            conn, user["user_id"], recipe_id
        )


@router.get("/favorites")
def get_favorites(user=Depends(get_current_user)):
    with get_connection() as conn:
        return list_favorites(conn, user["user_id"])


@router.get("/meal-history")
def get_history(user=Depends(get_current_user)):
    with get_connection() as conn:
        return list_meal_history(conn, user["user_id"])
