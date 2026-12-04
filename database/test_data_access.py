"""Quick check that the Data Access Layer works against snapmeal_db.
Run:  python test_data_access.py
Everything is rolled back at the end, so the database is left unchanged."""
from data_access import *

with get_connection() as conn:
    uid = create_user(conn, "tmp_user", "tmp_test@example.com", "PLACEHOLDER_HASH", "balanced", 2000, 100, 250, 65)
    assert get_user_by_email(conn, "tmp_test@example.com")["user_id"] == uid
    print("1. create_user / get_user_by_email ...... OK")

    update_user_profile(conn, uid, "low_carb", 1800, 130, 100, 90)
    assert get_user_by_id(conn, uid)["diet_type"] == "low_carb"
    print("2. update_user_profile .................. OK")

    add_allergy(conn, uid, "Peanuts")
    assert get_allergies(conn, uid) == ["peanuts"]
    print("3. add_allergy / get_allergies .......... OK")

    pb = get_or_create_ingredient(conn, "peanut butter", "nuts")
    rice = get_or_create_ingredient(conn, "rice", "grain")
    add_user_ingredient(conn, uid, rice, 500, "g", "manual")
    assert len(get_user_ingredients(conn, uid)) == 1
    print("4. ingredients / pantry ................. OK")

    rid = create_recipe(conn, uid, "Test Rice Bowl", "1. Cook. 2. Serve.", 20, 2,
                        [(rice, 200, "g", False), (pb, 1, "tbsp", True)],
                        {"calories": 800, "protein_g": 30, "carbohydrates_g": 100, "fat_g": 20})
    recipe = get_recipe(conn, rid)
    assert len(recipe["ingredients"]) == 2 and float(recipe["calories"]) == 800
    print("5. create_recipe / get_recipe ........... OK")

    assert recipe_contains_allergen(conn, rid, uid) is True
    print("6. allergen check (peanuts vs peanut butter) ... OK")

    update_recipe_servings_and_nutrition(conn, rid, 4,
        {"calories": 1600, "protein_g": 60, "carbohydrates_g": 200, "fat_g": 40})
    assert float(get_recipe(conn, rid)["calories"]) == 1600
    print("7. update servings + nutrition .......... OK")

    save_recipe(conn, uid, rid)
    assert len(get_saved_recipes(conn, uid)) == 1
    unsave_recipe(conn, uid, rid)
    assert len(get_saved_recipes(conn, uid)) == 0
    print("8. favorites save / unsave .............. OK")

    add_meal_history(conn, uid, rid)
    assert len(get_meal_history(conn, uid)) == 1
    print("9. meal history ......................... OK")

    conn.rollback()   # leave the database unchanged
print("\nALL TESTS PASSED")
