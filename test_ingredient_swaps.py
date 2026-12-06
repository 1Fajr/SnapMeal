"""
Tests for ingredient_swaps.py  (ONE file, three levels).

  A) Rules tests        - allergy / diet logic, no database.
  B) Service tests      - suggest/apply with a FAKE data layer, no database.
  C) Integration tests  - real PostgreSQL + data_access.py + ai_nutrition.py.

Run A + B (no setup):
    python -m pytest tests/test_ingredient_swaps.py -v

Run C too (needs a SEPARATE test database - schema.sql DROPS tables, never use snapmeal_db):
    psql -U postgres -c "CREATE DATABASE snapmeal_test;"
    psql -U postgres -d snapmeal_test -f schema.sql
    export TEST_DATABASE_URL="postgresql://localhost/snapmeal_test"      (Windows: set ...)
    python -m pytest tests/test_ingredient_swaps.py -v
Without TEST_DATABASE_URL the integration tests (C) are skipped, everything else still runs.
"""
import os
import sys
import types
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# data layer: real one if importable, otherwise a stub so that the module can be imported
try:
    from database import data_access as dal
except ImportError:
    try:
        import data_access as dal
    except ImportError:
        dal = types.ModuleType("data_access")
        for _n in ("get_allergies", "get_or_create_ingredient", "get_recipe",
                   "get_user_by_id", "update_recipe_servings_and_nutrition"):
            setattr(dal, _n, lambda *a, **k: None)
        sys.modules["data_access"] = dal

import ingredient_swaps as sw  # noqa: E402
from ingredient_swaps import (  # noqa: E402
    STATUS_AI_UNAVAILABLE, STATUS_NO_SAFE, STATUS_OK,
    diet_ok, get_safe_alternatives, matches_allergy, violates_diet,
)

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")

# Section B replaces functions on `sw` with fakes; put the real ones back after every test
_PATCHED = ("get_user_by_id", "get_allergies", "get_recipe", "get_or_create_ingredient",
            "replace_recipe_ingredient", "update_recipe_servings_and_nutrition")
_ORIGINALS = {n: getattr(sw, n) for n in _PATCHED}


@pytest.fixture(autouse=True)
def _restore_real_data_layer():
    yield
    for n, f in _ORIGINALS.items():
        setattr(sw, n, f)


# =====================================================================
# A) RULES TESTS
# =====================================================================
def fake_ai(candidates):
    return lambda ingredient, category: candidates


def run(candidates, allergies=(), diet=None, recipe=None, ingredient="milk", **kw):
    return get_safe_alternatives(ingredient, "dairy", allergies, diet,
                                 fake_ai(candidates), recipe, **kw)


# ---- allergy ----
def test_allergy_exact_name():
    assert matches_allergy("peanut butter", ["peanut"])

def test_allergy_expanded_keyword():
    assert matches_allergy("almond milk", ["nuts"])

def test_allergy_case_and_spaces_ignored():
    assert matches_allergy("  Almond   MILK ", ["Nuts"])

def test_no_allergy_no_match():
    assert not matches_allergy("oat milk", ["nuts"])

def test_empty_allergy_list():
    assert not matches_allergy("milk", [])


# ---- diet ----
def test_vegan_blocks_dairy():
    assert violates_diet("cheese", "vegan")

def test_no_diet_allows_all():
    assert not violates_diet("cheese", None)

def test_unknown_diet_allows_all():
    assert not violates_diet("cheese", "something-new")


# ---- get_safe_alternatives ----
def test_returns_safe_alternatives():
    r = run(["oat milk", "soy milk"])
    assert r["status"] == STATUS_OK
    assert r["alternatives"] == ["oat milk", "soy milk"]

def test_removes_allergen_candidates():
    r = run(["almond milk", "oat milk"], allergies=["nuts"])
    assert r["alternatives"] == ["oat milk"]

def test_removes_diet_violations():
    r = run(["cheese", "oat milk"], diet="vegan")
    assert r["alternatives"] == ["oat milk"]

def test_no_safe_alternative_message():
    r = run(["almond milk", "cashew milk"], allergies=["nuts"])
    assert r["status"] == STATUS_NO_SAFE
    assert r["alternatives"] == []
    assert r["message"]

def test_ai_failure_is_handled():
    def broken(i, c):
        raise TimeoutError()
    r = get_safe_alternatives("milk", "dairy", [], None, broken)
    assert r["status"] == STATUS_AI_UNAVAILABLE

def test_ai_returns_garbage():
    r = get_safe_alternatives("milk", "dairy", [], None, lambda i, c: "oops")
    assert r["status"] == STATUS_NO_SAFE

def test_original_ingredient_not_suggested():
    r = run(["Milk", "oat milk"])
    assert r["alternatives"] == ["oat milk"]

def test_ingredient_already_in_recipe_not_suggested():
    r = run(["oat milk", "soy milk"], recipe=["oat milk"])
    assert r["alternatives"] == ["soy milk"]

def test_duplicates_removed():
    r = run(["oat milk", "OAT  milk", "oat milk"])
    assert r["alternatives"] == ["oat milk"]

def test_dict_candidates_supported():
    r = run([{"name": "Oat Milk"}, {"name": "almond milk"}], allergies=["nuts"])
    assert r["alternatives"] == ["oat milk"]

def test_limit_respected():
    r = run(["a1", "a2", "a3", "a4"], limit=2)
    assert len(r["alternatives"]) == 2

def test_empty_ingredient_raises():
    try:
        run(["x"], ingredient="   ")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_oat_milk_is_safe_for_lactose_allergy():
    assert not matches_allergy("oat milk", ["lactose"])

def test_real_milk_still_blocked_for_lactose_allergy():
    assert matches_allergy("whole milk", ["lactose"])
    assert matches_allergy("cheddar cheese", ["dairy"])

def test_whey_still_blocked_even_with_plant_word():
    assert matches_allergy("pea whey", ["dairy"])

def test_almond_milk_still_blocked_for_nut_allergy():
    assert matches_allergy("almond milk", ["nuts"])

def test_peanut_butter_blocked_for_peanut_but_not_dairy():
    assert matches_allergy("peanut butter", ["peanut"])
    assert not matches_allergy("peanut butter", ["dairy"])

def test_plant_milk_allowed_for_vegan():
    assert not violates_diet("oat milk", "vegan")
    assert violates_diet("whole milk", "vegan")

def test_full_dairy_allergy_scenario():
    r = run(["almond milk", "oat milk", "goat milk", "butter"], allergies=["lactose"])
    assert r["alternatives"] == ["almond milk", "oat milk"]


# ---- new rules: tags, category, unknown diets, singular handling ----

def test_allergen_tags_block():
    assert matches_allergy("oat milk", ["gluten"], "plant_milk", ["gluten", "oats"])

def test_allergen_tags_plural_singular():
    assert matches_allergy("almond milk", ["nuts"], "plant_milk", ["tree nuts", "almond"])
    assert matches_allergy("almond milk", ["tree nuts"], None, ["nuts"])

def test_category_equal_to_allergy_blocks():
    assert matches_allergy("salmon", ["fish"], "fish")

def test_plant_milk_category_does_not_trigger_milk_allergy_by_category():
    assert not matches_allergy("oat milk", ["lactose"], "plant_milk", ["gluten"])

def test_lactose_blocks_real_dairy_names():
    assert matches_allergy("cow milk", ["lactose"])
    assert matches_allergy("cheddar cheese", ["lactose"])

def test_oat_counts_as_gluten_risk_by_name():
    assert matches_allergy("oat milk", ["gluten"])

def test_unknown_diet_does_not_block_everything():
    assert diet_ok("high_protein", ["balanced", "vegan"], "lentils")
    assert diet_ok("halal", ["balanced"], "lentils")

def test_halal_blocks_pork():
    assert not diet_ok("halal", None, "pork sausage")

def test_tagged_diet_needs_tag():
    assert diet_ok("vegan", ["vegan"], "tofu")
    assert not diet_ok("vegan", ["balanced"], "tofu")
    assert diet_ok("vegan", None, "tofu")  # AI candidate: keywords only

def test_diet_name_variants_normalized():
    assert diet_ok("Low-Carb", ["low_carb"], "spinach")
    assert diet_ok("balanced", [], "anything")
    assert diet_ok(None, [], "anything")


# =====================================================================
# B) SERVICE TESTS (fake data layer)
# =====================================================================
class Env:
    """Installs a fake DAL on the module and records the writes."""

    def __init__(self, user=None, allergies=(), recipe=None):
        self.user = {"user_id": 1, "diet_type": None} if user is None else user
        self.user = self.user or None
        self.allergies = list(allergies)
        self.recipe = recipe
        self.replaced, self.nutrition_writes, self.created = [], [], []
        sw.get_user_by_id = lambda conn, uid: self.user
        sw.get_allergies = lambda conn, uid: self.allergies
        sw.get_recipe = lambda conn, rid: self.recipe
        sw.get_or_create_ingredient = self._get_or_create
        sw.replace_recipe_ingredient = lambda conn, r, o, n: self.replaced.append((r, o, n))
        sw.update_recipe_servings_and_nutrition = lambda conn, r, s, n: self.nutrition_writes.append((r, s, n))

    def _get_or_create(self, conn, name, category=None):
        self.created.append(name)
        return {"almond milk": 20, "oat milk": 21, "cow milk": 22, "honey": 23,
                "tofu": 24, "olive oil": 25}.get(name, 99)


def make_recipe(owner=1, ingredients=None):
    return {
        "recipe_id": 7, "created_for_user_id": owner, "servings": 2,
        "calories": 400, "protein_g": 40, "carbohydrates_g": 30, "fat_g": 12,
        "ingredients": ingredients or [
            {"ingredient_id": 10, "name": "milk", "category": "dairy"},
            {"ingredient_id": 11, "name": "Chicken Breast", "category": "meat"},
        ],
    }


def suggest(env, ingredient="milk", **kw):
    return sw.suggest_swaps_for_ingredient(object(), 1, ingredient, **kw)


def names(res):
    return [s["to_ingredient"] for s in res["swaps"]]


def raises(exc, fn):
    try:
        fn()
    except exc:
        return True
    return False


# ------------------------- suggest -------------------------
def test_dairy_allergy_still_gets_plant_milks():
    e = Env(allergies=["dairy"])
    assert names(suggest(e)) == ["almond milk", "oat milk"]

def test_lactose_allergy_gets_plant_milks():
    e = Env(allergies=["lactose"])
    assert names(suggest(e)) == ["almond milk", "oat milk"]

def test_nut_allergy_removes_almond_milk():
    e = Env(allergies=["nuts"])
    assert names(suggest(e)) == ["oat milk"]

def test_nut_and_gluten_allergy_leaves_nothing():
    res = suggest(Env(allergies=["nuts", "gluten"]))
    assert res["status"] == sw.STATUS_NO_SAFE and res["swaps"] == []

def test_vegan_cheese_swaps():
    e = Env(user={"user_id": 1, "diet_type": "vegan"})
    assert names(suggest(e, "cheese")) == ["spinach", "tofu"]

def test_unknown_diet_does_not_block_swaps():
    e = Env(user={"user_id": 1, "diet_type": "halal"})
    assert names(suggest(e)) == ["almond milk", "oat milk"]

def test_swap_already_in_recipe_is_skipped():
    e = Env()
    assert names(suggest(e, recipe_ingredients=["oat milk"])) == ["almond milk"]

def test_user_not_found_fails_closed():
    e = Env(user={})  # falsy -> None
    assert raises(ValueError, lambda: suggest(e))

def test_unknown_ingredient_without_ai():
    res = suggest(Env(), "saffron")
    assert res["status"] == sw.STATUS_NOT_IN_CATALOG

def test_unknown_ingredient_uses_ai_with_filtering():
    e = Env(allergies=["nuts"])
    res = suggest(e, "saffron", ai_suggest=lambda i, c: ["turmeric", "almond paste"])
    assert res["status"] == sw.STATUS_OK
    assert names(res) == ["turmeric"]
    assert res["swaps"][0]["source"] == "ai" and res["swaps"][0]["nutrition_delta"] is None

def test_ai_failure_reported():
    def boom(i, c):
        raise TimeoutError()
    res = suggest(Env(), "saffron", ai_suggest=boom)
    assert res["status"] == sw.STATUS_AI_UNAVAILABLE

def test_empty_ingredient_rejected():
    assert raises(ValueError, lambda: suggest(Env(), "  "))


# ------------------------- apply -------------------------
def apply(env, new="almond milk", old="milk", **kw):
    return sw.apply_ingredient_swap(object(), 1, 7, old, new, **kw)

def test_apply_happy_path():
    e = Env(recipe=make_recipe())
    res = apply(e)
    assert res["success"] and res["nutrition_updated"]
    assert e.replaced == [(7, 10, 20)]
    # 400 - 15 = 385 calories (servings unchanged)
    assert res["nutrition"]["calories"] == 385.0
    assert e.nutrition_writes[0][2]["calories"] == 385.0

def test_apply_recipe_not_found():
    assert raises(ValueError, lambda: apply(Env(recipe=None)))

def test_apply_other_users_recipe_forbidden():
    assert raises(PermissionError, lambda: apply(Env(recipe=make_recipe(owner=2))))

def test_apply_user_missing_fails_closed():
    assert raises(ValueError, lambda: apply(Env(user={}, recipe=make_recipe())))

def test_apply_blocked_by_allergy_from_catalog_tags():
    e = Env(allergies=["nuts"], recipe=make_recipe())
    assert raises(ValueError, lambda: apply(e))
    assert e.replaced == [] and e.nutrition_writes == []

def test_apply_custom_real_milk_blocked_for_lactose():
    e = Env(allergies=["lactose"], recipe=make_recipe())
    assert raises(ValueError, lambda: apply(e, new="cow milk"))

def test_apply_custom_swap_checks_diet_too():
    e = Env(user={"user_id": 1, "diet_type": "vegan"}, recipe=make_recipe())
    assert raises(ValueError, lambda: apply(e, new="honey"))

def test_apply_old_ingredient_missing():
    assert raises(ValueError, lambda: apply(Env(recipe=make_recipe()), old="butter"))

def test_apply_new_already_in_recipe():
    rec = make_recipe(ingredients=[
        {"ingredient_id": 10, "name": "milk", "category": "dairy"},
        {"ingredient_id": 20, "name": "almond milk", "category": "plant_milk"},
    ])
    assert raises(ValueError, lambda: apply(Env(recipe=rec)))

def test_apply_custom_swap_does_not_invent_nutrition():
    e = Env(recipe=make_recipe())
    res = apply(e, new="olive oil", old="milk")
    # olive oil is not a catalog swap for milk -> custom
    assert res["nutrition_updated"] is False
    assert res["nutrition"]["calories"] == 400.0
    assert e.nutrition_writes == []
    assert e.replaced == [(7, 10, 25)]

def test_apply_empty_new_name():
    assert raises(ValueError, lambda: apply(Env(recipe=make_recipe()), new="  "))

def test_apply_name_normalization():
    e = Env(recipe=make_recipe())
    res = apply(e, new="  Almond   MILK ", old=" MILK ")
    assert res["swapped_to"] == "almond milk" and res["swapped_from"] == "milk"

def test_apply_case_insensitive_recipe_lookup():
    e = Env(recipe=make_recipe())
    res = apply(e, new="salmon", old="CHICKEN breast")
    assert res["success"] and e.replaced[0][1] == 11


# =====================================================================
# C) INTEGRATION TESTS (real PostgreSQL)
# =====================================================================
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


def db_make_recipe(conn, user_id, items=None, servings=2, nutrition=None):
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
    rid = db_make_recipe(conn, uid)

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
    rid = db_make_recipe(conn, uid)
    res = sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    stored = stored_nutrition(conn, rid)
    for k in stored:
        assert res["nutrition"][k] == stored[k]


def test_two_swaps_in_a_row_accumulate(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "almond milk")      # -15 cal
    sw.apply_ingredient_swap(conn, uid, rid, "chicken breast", "salmon")  # +40 cal
    assert stored_nutrition(conn, rid)["calories"] == 425.0
    assert set(ing_map(conn, rid)) == {"almond milk", "salmon"}


def test_servings_are_not_changed_by_a_swap(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid, servings=3)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert float(dal.get_recipe(conn, rid)["servings"]) == 3.0


def test_nutrition_never_goes_negative(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid, items=[("cheese", "dairy", 50, "g")],
                      nutrition={"calories": 30, "protein_g": 1, "carbohydrates_g": 1, "fat_g": 1})
    sw.apply_ingredient_swap(conn, uid, rid, "cheese", "spinach")  # delta is bigger than the values
    after = stored_nutrition(conn, rid)
    assert all(v >= 0 for v in after.values())


def test_custom_swap_changes_ingredient_but_not_nutrition(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid)
    before = stored_nutrition(conn, rid)
    res = sw.apply_ingredient_swap(conn, uid, rid, "milk", "olive oil")
    assert res["nutrition_updated"] is False
    assert "olive oil" in ing_map(conn, rid)
    assert stored_nutrition(conn, rid) == before


def test_swap_creates_a_new_ingredient_row_when_needed(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid)
    name = "special-" + uuid.uuid4().hex[:6]
    sw.apply_ingredient_swap(conn, uid, rid, "milk", name)
    assert name in ing_map(conn, rid)


# ----------------------------- blocked swaps leave the DB untouched -----------------------------
def test_allergy_blocks_swap_and_recipe_is_unchanged(conn):
    uid = make_user(conn, allergies=["nuts"])
    rid = db_make_recipe(conn, uid)
    before_ing, before_nut = ing_map(conn, rid), stored_nutrition(conn, rid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "milk", "almond milk")
    assert ing_map(conn, rid) == before_ing
    assert stored_nutrition(conn, rid) == before_nut


def test_lactose_allergy_blocks_custom_dairy_swap(conn):
    uid = make_user(conn, allergies=["lactose"])
    rid = db_make_recipe(conn, uid, items=[("butter", "dairy", 20, "g")])
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "butter", "cheddar cheese")
    assert set(ing_map(conn, rid)) == {"butter"}


def test_vegan_blocks_custom_non_vegan_swap(conn):
    uid = make_user(conn, diet="vegan")
    rid = db_make_recipe(conn, uid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "milk", "honey")


def test_other_users_recipe_is_forbidden_and_unchanged(conn):
    owner, intruder = make_user(conn), make_user(conn)
    rid = db_make_recipe(conn, owner)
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
    rid = db_make_recipe(conn, uid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "butter", "oat milk")


def test_swap_to_an_ingredient_already_in_recipe_is_rejected(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid, items=[("milk", "dairy", 200, "ml"), ("oat milk", "plant_milk", 100, "ml")])
    before = ing_map(conn, rid)
    with pytest.raises(ValueError):
        sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert ing_map(conn, rid) == before


def test_recipe_whose_owner_was_deleted_cannot_be_swapped(conn):
    owner, other = make_user(conn), make_user(conn)
    rid = db_make_recipe(conn, owner)
    conn.execute("DELETE FROM users WHERE user_id=%s", (owner,))   # created_for_user_id -> NULL
    with pytest.raises(PermissionError):
        sw.apply_ingredient_swap(conn, other, rid, "milk", "oat milk")


# ----------------------------- swaps with the other DAL features -----------------------------
def test_saved_recipe_still_listed_after_swap(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid)
    dal.save_recipe(conn, uid, rid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert [r["recipe_id"] for r in dal.get_saved_recipes(conn, uid)] == [rid]


def test_meal_history_entry_still_valid_after_swap(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid)
    dal.add_meal_history(conn, uid, rid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    assert [h["recipe_id"] for h in dal.get_meal_history(conn, uid)] == [rid]


def test_swap_then_suggest_again_does_not_offer_the_new_ingredient(conn):
    uid = make_user(conn)
    rid = db_make_recipe(conn, uid)
    sw.apply_ingredient_swap(conn, uid, rid, "milk", "oat milk")
    recipe_names = [i["name"] for i in dal.get_recipe(conn, rid)["ingredients"]]
    res = sw.suggest_swaps_for_ingredient(conn, uid, "milk", recipe_ingredients=recipe_names)
    assert "oat milk" not in names(res)