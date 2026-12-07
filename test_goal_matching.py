"""
Tests for goal_matching.py (SDD 5.7). No database needed.

Run:  python -m pytest test_goal_matching.py -v

Tests named tc13 ... tc16 are the STS test cases TC-13 to TC-16.
"""
import pytest

from goal_matching import (
    MODE_FLAG,
    goal_score,
    match_recipes,
    match_recipes_for_user,
    per_meal_targets,
)


def recipe(title, ingredients, calories=None, protein=None, carbs=None, fat=None, servings=1):
    r = {"title": title, "servings": servings, "ingredients": ingredients,
         "instructions": ["Prepare", "Serve"]}
    if calories is not None:
        r["nutrition"] = {"calories": calories, "protein_g": protein,
                          "carbohydrates_g": carbs, "fat_g": fat}
    return r


def titles(result):
    return [r["title"] for r in result["recipes"]]


# ---------------------------------------------------------------- STS cases
def test_tc13_exclude_recipe_with_user_allergen():
    candidates = [
        recipe("Peanut Noodles", ["noodles", "peanuts", "soy sauce"]),
        recipe("Vegetable Rice", ["rice", "carrot", "peas"]),
    ]
    result = match_recipes(candidates, allergies=["peanuts"])

    assert titles(result) == ["Vegetable Rice"]
    assert result["excluded"][0]["title"] == "Peanut Noodles"
    assert result["excluded"][0]["reason"] == "allergy"


def test_tc14_multiple_allergies_ignore_letter_case():
    candidates = [
        recipe("Shrimp Pasta", ["pasta", "Shrimp", "garlic"]),
        recipe("Creamy Soup", ["potato", "MILK", "onion"]),
        recipe("Grilled Chicken Salad", ["chicken breast", "lettuce", "olive oil"]),
    ]
    result = match_recipes(candidates, allergies=["Milk", "Shrimp"])

    assert titles(result) == ["Grilled Chicken Salad"]
    assert {e["title"] for e in result["excluded"]} == {"Shrimp Pasta", "Creamy Soup"}


def test_tc15_exclude_recipe_that_violates_diet_type():
    candidates = [
        recipe("Chicken Kabsa", ["chicken", "rice", "onion"]),
        recipe("Lentil Soup", ["lentils", "onion", "cumin"]),
    ]
    result = match_recipes(candidates, diet_type="vegetarian")

    assert titles(result) == ["Lentil Soup"]
    assert result["excluded"] == [
        {"title": "Chicken Kabsa", "reason": "diet_type", "ingredients": ["chicken"]}
    ]


def test_tc16_rank_by_closeness_to_macro_targets():
    targets = {"daily_calorie_goal": 2000, "daily_protein_goal": 150,
               "daily_carbs_goal": 200, "daily_fat_goal": 67}
    candidates = [
        recipe("B", ["pasta", "cream sauce"], 1050, 15, 140, 45),
        recipe("C", ["rice", "vegetables"], 400, 15, 60, 10),
        recipe("A", ["chicken breast", "rice"], 650, 48, 65, 22),
    ]
    result = match_recipes(candidates, targets=targets)

    assert titles(result) == ["A", "C", "B"]
    assert result["recipes"][0]["goal_match"] is True
    assert result["recipes"][2]["goal_match"] is False


# ---------------------------------------------------------------- extra checks
def test_no_allergies_no_diet_keeps_everything():
    candidates = [recipe("X", ["egg"]), recipe("Y", ["milk"])]
    result = match_recipes(candidates)
    assert titles(result) == ["X", "Y"]          # original order kept when no targets
    assert result["excluded"] == []


def test_flag_mode_keeps_unsafe_recipe_with_warning_at_the_end():
    candidates = [recipe("Peanut Noodles", ["peanut butter", "noodles"]),
                  recipe("Rice Bowl", ["rice"])]
    result = match_recipes(candidates, allergies=["peanuts"], allergy_mode=MODE_FLAG)

    assert titles(result) == ["Rice Bowl", "Peanut Noodles"]
    assert result["recipes"][1]["allergy_warning"] == ["peanut butter"]


def test_balanced_diet_blocks_nothing():
    result = match_recipes([recipe("Chicken Kabsa", ["chicken", "rice"])], diet_type="balanced")
    assert titles(result) == ["Chicken Kabsa"]


def test_ingredients_as_dicts_are_supported():
    candidates = [recipe("Omelette", [{"name": "Egg", "quantity": 2}])]
    result = match_recipes(candidates, allergies=["eggs"])
    assert result["recipes"] == []


def test_recipe_without_nutrition_goes_last_and_does_not_crash():
    targets = {"daily_calorie_goal": 1800}
    candidates = [recipe("No data", ["rice"]), recipe("Good", ["rice"], 600, 30, 70, 20)]
    result = match_recipes(candidates, targets=targets)
    assert titles(result) == ["Good", "No data"]
    assert result["recipes"][1]["goal_score"] is None


def test_nutrition_is_compared_per_serving():
    targets = {"calories": 1800, "protein_g": 90, "carbohydrates_g": 225, "fat_g": 60}
    whole = recipe("4 servings", ["rice"], 2400, 120, 300, 80, servings=4)   # 600/30/75/20 each
    result = match_recipes([whole], targets=targets)
    assert result["recipes"][0]["goal_score"] == 100.0


def test_invalid_items_are_skipped():
    result = match_recipes([None, "text", recipe("Ok", ["rice"])])
    assert titles(result) == ["Ok"]


def test_per_meal_targets_and_score_helpers():
    assert per_meal_targets({"daily_calorie_goal": 2100, "daily_fat_goal": None}) == {"calories": 700.0}
    assert goal_score({"calories": 700, "protein_g": 0, "carbohydrates_g": 0, "fat_g": 0},
                      {"calories": 700.0}) == 100.0
    assert goal_score(None, {"calories": 700.0}) is None
    with pytest.raises(ValueError):
        per_meal_targets({}, meals_per_day=0)
    with pytest.raises(ValueError):
        match_recipes([], allergy_mode="ignore")


def test_match_recipes_for_user_reads_profile(monkeypatch):
    import database.data_access as dal
    monkeypatch.setattr(dal, "get_user_by_id", lambda conn, uid: {
        "user_id": uid, "diet_type": "vegetarian", "daily_calorie_goal": 2000,
        "daily_protein_goal": None, "daily_carbs_goal": None, "daily_fat_goal": None})
    monkeypatch.setattr(dal, "get_allergies", lambda conn, uid: ["milk"])

    candidates = [recipe("Cheese Pasta", ["pasta", "milk"]),
                  recipe("Beef Stew", ["beef", "potato"]),
                  recipe("Veggie Rice", ["rice", "peas"], 650, 15, 120, 10)]
    result = match_recipes_for_user(conn=None, user_id=5, candidates=candidates)

    assert titles(result) == ["Veggie Rice"]
    assert {e["reason"] for e in result["excluded"]} == {"allergy", "diet_type"}
