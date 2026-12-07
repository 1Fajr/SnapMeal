"""
Tests for user_profile.py (SDD 5.1). No database needed: a small in-memory
fake replaces the Data Access Layer functions.

Run:  python -m pytest test_user_profile.py -v

Tests named tc03 ... tc06 are the STS test cases TC-03 to TC-06.
"""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import user_profile as up


class FakeDB:
    """Stores one user and their allergies in memory."""

    def __init__(self):
        self.user = {"user_id": 1, "username": "snapuser09", "email": "snapuser09@example.com",
                     "diet_type": None, "daily_calorie_goal": None, "daily_protein_goal": None,
                     "daily_carbs_goal": None, "daily_fat_goal": None}
        self.allergies = set()


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()

    def get_user_by_id(conn, uid):
        return dict(fake.user) if uid == fake.user["user_id"] else None

    def update_username(conn, uid, name):
        fake.user["username"] = name

    def update_user_profile(conn, uid, diet, cal, pro, carb, fat):
        fake.user.update(diet_type=diet, daily_calorie_goal=cal, daily_protein_goal=pro,
                         daily_carbs_goal=carb, daily_fat_goal=fat)

    monkeypatch.setattr(up, "get_user_by_id", get_user_by_id)
    monkeypatch.setattr(up, "update_username", update_username)
    monkeypatch.setattr(up, "update_user_profile", update_user_profile)
    monkeypatch.setattr(up, "get_allergies", lambda conn, uid: list(fake.allergies))
    monkeypatch.setattr(up, "add_allergy", lambda conn, uid, n: fake.allergies.add(n))
    monkeypatch.setattr(up, "remove_allergy", lambda conn, uid, n: fake.allergies.discard(n))
    return fake


def valid_body(**changes):
    body = {"username": "Layan", "diet_type": "balanced", "daily_calorie_goal": 2000,
            "daily_protein_goal": 150, "daily_carbs_goal": 200, "daily_fat_goal": 67,
            "allergies": []}
    body.update(changes)
    return body


# ---------------------------------------------------------------- STS cases
def test_tc03_update_profile_name_is_saved(db):
    profile = up.save_profile(None, 1, up.ProfileUpdate(**valid_body(username="Layan Fahad")))

    assert profile["username"] == "Layan Fahad"
    assert db.user["username"] == "Layan Fahad"
    assert profile["daily_calorie_goal"] == 2000.0


def test_tc04_empty_name_is_rejected_and_nothing_saved(db):
    with pytest.raises(ValidationError) as error:
        up.ProfileUpdate(**valid_body(username="   "))

    assert "Full name is required" in str(error.value)
    assert db.user["username"] == "snapuser09"       # unchanged


def test_tc05_add_peanut_and_milk_allergies(db):
    profile = up.save_profile(None, 1, up.ProfileUpdate(**valid_body(allergies=["Peanuts", "Milk"])))

    assert profile["allergies"] == ["milk", "peanuts"]
    assert db.allergies == {"milk", "peanuts"}


def test_tc06_remove_milk_keeps_peanut(db):
    up.save_profile(None, 1, up.ProfileUpdate(**valid_body(allergies=["peanuts", "milk"])))
    profile = up.save_profile(None, 1, up.ProfileUpdate(**valid_body(allergies=["peanuts"])))

    assert profile["allergies"] == ["peanuts"]


# ---------------------------------------------------------------- extra checks
@pytest.mark.parametrize("field, value", [
    ("daily_calorie_goal", 20000),      # typo, far too high
    ("daily_calorie_goal", 100),        # too low
    ("daily_protein_goal", -5),         # negative
    ("daily_fat_goal", "abc"),          # not a number
])
def test_out_of_range_targets_are_rejected(field, value):
    with pytest.raises(ValidationError):
        up.ProfileUpdate(**valid_body(**{field: value}))


def test_diet_type_is_normalized_and_checked():
    assert up.ProfileUpdate(**valid_body(diet_type="Low Carb")).diet_type == "low_carb"
    assert up.ProfileUpdate(**valid_body(diet_type="")).diet_type is None
    with pytest.raises(ValidationError):
        up.ProfileUpdate(**valid_body(diet_type="pizza only"))


def test_allergy_names_are_cleaned_and_deduplicated():
    body = up.ProfileUpdate(**valid_body(allergies=[" Tree  Nuts", "tree nuts", "SOY"]))
    assert body.allergies == ["tree nuts", "soy"]
    with pytest.raises(ValidationError):
        up.ProfileUpdate(**valid_body(allergies=["  "]))
    with pytest.raises(ValidationError):
        up.AllergyRequest(allergy_name="x" * 101)


def test_missing_user_returns_404(db):
    with pytest.raises(HTTPException) as error:
        up.build_profile(None, 999)
    assert error.value.status_code == 404


def test_options_match_goal_matching_rules():
    from ingredient_swaps import ALLERGEN_KEYWORDS, DIET_EXCLUDED_KEYWORDS

    options = up.profile_options()
    for diet in options["diet_types"]:
        assert diet == "balanced" or diet in DIET_EXCLUDED_KEYWORDS
    for allergy in options["allergies"]:
        assert allergy in ALLERGEN_KEYWORDS
