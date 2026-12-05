"""
Integration tests: Ingredient Swaps + data_access.py + ai_nutrition.py on a REAL PostgreSQL.

Setup (once), on a SEPARATE test database - schema.sql DROPS tables, never use snapmeal_db:
    psql -U postgres -c "CREATE DATABASE snapmeal_test;"
    psql -U postgres -d snapmeal_test -f schema.sql
Run:
    export TEST_DATABASE_URL="postgresql://localhost/snapmeal_test"
    pytest tests/test_swaps_integration.py -v

Every test runs in one transaction that is rolled back at the end, so the database stays clean.
Without TEST_DATABASE_URL the whole file is skipped.
"""
import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from database import data_access as dal
except ImportError:
    import data_access as dal

import ingredient_swaps as sw  # noqa: E402

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def conn():
    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    psycopg = pytest.importorskip("psycopg")
    from psycopg.rows import dict_row
    try:
        c = psycopg.connect(TEST_DB_URL, row_factory=dict_row)
    except Exception as exc:  # DB down / wrong URL
        pytest.skip(f"cannot connect to test database: {exc}")
    try:
        yield c
    finally:
        c.rollback()
        c.close()


# ----------------------------- helpers -----------------------------
def make_user(conn, diet=None, allergies=()):
    uid = dal.create_user(conn, "t_" + uuid.uuid4().hex[:8], uuid.uuid4().hex + "@test.com", "hash", diet_type=diet)
    for a in allergies:
        dal.add_allergy(conn, uid, a)
    return uid


def make_recipe(conn, user_id, items=None, servings=2, nutrition=None):
    """items: [(name, category, quantity, unit)]"""
    items = items or [("milk", "dairy", 200, "ml"), ("chicken breast", "meat", 150, "g")]
    ingredients = [(dal.get_or_create_ingredient(conn, n, c), q, u, False) for n, c, q, u in items]
    nutrition = nutrition or {"calories": 400, "protein_g": 40, "carbohydrates_g": 30, "fat_g": 12}
    return dal.create_recipe(conn, user_id, "Test recipe", "Mix.\nServe.", 15, servings, ingredients, nutrition)


def ing_map(conn, recipe_id):
    """{name: (quantity, unit)} of the recipe as stored in the database."""
    return {i["name"]: (float(i["quantity"]), i["unit"]) for i in dal.get_recipe(conn, recipe_id)["ingredients"]}


def stored_nutrition(conn, recipe_id):
    r = dal.get_recipe(conn, recipe_id)
    return {k: float(r[k]) for k in ("calories", "protein_g", "carbohydrates_g", "fat_g")}


def names(res):
    return [s["to_ingredient"] for s in res["swaps"]]


# ----------------------------- suggestions on real data -----------------------------
def test_dairy_allergic_user_gets_plant_milks(conn):
    uid = make_user(conn, allergies=["dairy"])
    res = sw.suggest_swaps_for_ingredient(conn, uid, "milk")
    assert names(res) == ["almond milk", "oat milk"]


def test_allergies_are_read_from_the_database(conn):
    uid = make_user(conn, allergies=["nuts"])
    assert names(sw.suggest_swaps_for_ingredient(conn, uid, "milk")) == ["oat milk"]
    dal.add_allergy(conn, uid, "gluten")
    res = sw.suggest_swaps_for_ingredient(conn, uid, "milk")
    assert res["status"] == sw.STATUS_NO_SAFE


def test_allergy_added_with_odd_casing_still_blocks(conn):
    uid = make_user(conn, allergies=["  NUTS "])  # add_allergy lowercases/strips
    assert names(sw.suggest_swaps_for_ingredient(conn, uid, "milk")) == ["oat milk"]


def test_vegan_user_chicken_swaps(conn):
    uid = make_user(conn, diet="vegan")
    assert names(sw.suggest_swaps_for_ingredient(conn, uid, "chicken breast")) == ["lentils"]


def test_unknown_user_is_rejected(conn):
    with pytest.raises(ValueError):
        sw.suggest_swaps_for_ingredient(conn, 999999999, "milk")


def test_ai_fallback_results_are_filtered_with_real_allergies(conn):
    uid = make_user(conn, allergies=["nuts"])
    res = sw.suggest_swaps_for_ingredient(conn, uid, "saffron", ai_suggest=lambda i, c: ["turmeric", "almond paste"])
    assert names(res) == ["turmeric"]


# ----------------------------- applying a swap -----------------------------
def test_apply_swap_updates_ingredient_and_nutrition_in_db(conn):
    uid = make_user(conn, allergies=["dairy"])
    rid = make_recipe(conn, uid)

    res = sw.apply_ingredient_swap(conn, uid, rid, "milk", "almond milk")

    assert res["success"] and res["nutrition_updated"]
    stored = ing_map(conn, rid)
    assert "milk" not in stored and "almond milk" in stored
    assert stored["almond milk"] == (200.0, "ml")          # quantity/unit kept
    assert stored["chicken breast"] == (150.0, "g")        # other rows untouched
    assert stored_nutrition(conn, rid) == {"calories": 385.0, "protein_g": 38.0,
                                           "carbohydrates_g": 27.0, "fat_g": 11.5}
    assert res["nutrition"]["status"] == "verified"


def test_returned_nutrition_matches_what_is_stored(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    res = sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    stored = stored_nutrition(conn, rid)
    for k in stored:
        assert res["nutrition"][k] == stored[k]


def test_two_swaps_in_a_row_accumulate(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "almond milk")      # -15 cal
    sw.apply_ingredient_swap(conn, uid, rid, "chicken breast", "salmon")  # +40 cal
    assert stored_nutrition(conn, rid)["calories"] == 425.0
    assert set(ing_map(conn, rid)) == {"almond milk", "salmon"}


def test_servings_are_not_changed_by_a_swap(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid, servings=3)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert float(dal.get_recipe(conn, rid)["servings"]) == 3.0


def test_nutrition_never_goes_negative(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid, items=[("cheese", "dairy", 50, "g")],
                      nutrition={"calories": 30, "protein_g": 1, "carbohydrates_g": 1, "fat_g": 1})
    sw.apply_ingredient_swap(conn, uid, rid, "cheese", "spinach")  # delta is bigger than the values
    after = stored_nutrition(conn, rid)
    assert all(v >= 0 for v in after.values())


def test_custom_swap_changes_ingredient_but_not_nutrition(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    before = stored_nutrition(conn, rid)
    res = sw.apply_ingredient_swap(conn, uid, rid, "milk", "olive oil")
    assert res["nutrition_updated"] is False
    assert "olive oil" in ing_map(conn, rid)
    assert stored_nutrition(conn, rid) == before


def test_swap_creates_a_new_ingredient_row_when_needed(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    name = "special-" + uuid.uuid4().hex[:6]
    sw.apply_ingredient_swap(conn, uid, rid, "milk", name)
    assert name in ing_map(conn, rid)


# ----------------------------- blocked swaps leave the DB untouched -----------------------------
def test_allergy_blocks_swap_and_recipe_is_unchanged(conn):
    uid = make_user(conn, allergies=["nuts"])
    rid = make_recipe(conn, uid)
    before_ing, before_nut = ing_map(conn, rid), stored_nutrition(conn, rid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "milk", "almond milk")
    assert ing_map(conn, rid) == before_ing
    assert stored_nutrition(conn, rid) == before_nut


def test_lactose_allergy_blocks_custom_dairy_swap(conn):
    uid = make_user(conn, allergies=["lactose"])
    rid = make_recipe(conn, uid, items=[("butter", "dairy", 20, "g")])
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "butter", "cheddar cheese")
    assert set(ing_map(conn, rid)) == {"butter"}


def test_vegan_blocks_custom_non_vegan_swap(conn):
    uid = make_user(conn, diet="vegan")
    rid = make_recipe(conn, uid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "milk", "honey")


def test_other_users_recipe_is_forbidden_and_unchanged(conn):
    owner, intruder = make_user(conn), make_user(conn)
    rid = make_recipe(conn, owner)
    before = ing_map(conn, rid)
    with pytest.raises(PermissionError):
        sw.apply_ingredient_swap(conn, intruder, rid, "milk", "oat milk")
    assert ing_map(conn, rid) == before


def test_missing_recipe(conn):
    uid = make_user(conn)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, 999999999, "milk", "oat milk")


def test_ingredient_not_in_recipe(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "butter", "oat milk")


def test_swap_to_an_ingredient_already_in_recipe_is_rejected(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid, items=[("milk", "dairy", 200, "ml"), ("oat milk", "plant_milk", 100, "ml")])
    before = ing_map(conn, rid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert ing_map(conn, rid) == before


def test_recipe_whose_owner_was_deleted_cannot_be_swapped(conn):
    owner, other = make_user(conn), make_user(conn)
    rid = make_recipe(conn, owner)
    conn.execute("DELETE FROM users WHERE user_id=%s", (owner,))   # created_for_user_id -> NULL
    with pytest.raises(PermissionError):
        sw.apply_ingredient_swap(conn, other, rid, "milk", "oat milk")


# ----------------------------- swaps with the other DAL features -----------------------------
def test_saved_recipe_still_listed_after_swap(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    dal.save_recipe(conn, uid, rid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert [r["recipe_id"] for r in dal.get_saved_recipes(conn, uid)] == [rid]


def test_meal_history_entry_still_valid_after_swap(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    dal.add_meal_history(conn, uid, rid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert [h["recipe_id"] for h in dal.get_meal_history(conn, uid)] == [rid]


def test_swap_then_suggest_again_does_not_offer_the_new_ingredient(conn):
    uid = make_user(conn)
    rid = make_recipe(conn, uid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    recipe_names = [i["name"] for i in dal.get_recipe(conn, rid)["ingredients"]]
    res = sw.suggest_swaps_for_ingredient(conn, uid, "milk", recipe_ingredients=recipe_names)
    assert "oat milk" not in names(res)