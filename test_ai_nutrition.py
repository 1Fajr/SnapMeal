import pytest

import ai_nutrition as an


def valid_request(**overrides):
    data = {
        "ingredients": ["chicken breast", "rice"],
        "diet_type": "high_protein",
        "allergies": ["peanuts"],
        "macro_goals": {"calories": 600, "protein_g": 50, "carbohydrates_g": 55, "fat_g": 15},
        "servings": 2,
    }
    data.update(overrides)
    return data


def test_validate_recipes_json_filters_invalid_items():
    raw_json = """
    {
      "recipes": [
        {
          "title": "Chicken Bowl",
          "servings": 2,
          "ingredients": ["chicken breast", "rice"],
          "instructions": ["Cook rice", "Grill chicken"]
        },
        {
          "title": "Broken Recipe",
          "servings": 1,
          "ingredients": ["egg"]
        }
      ]
    }
    """
    result = an.validate_recipes_json(raw_json)
    assert result["valid"] is True
    assert len(result["recipes"]) == 1
    assert result["recipes"][0]["title"] == "Chicken Bowl"


def test_validate_recipes_json_rejects_broken_json():
    result = an.validate_recipes_json("{invalid json")
    assert result["valid"] is False
    assert result["recipes"] == []


def test_calculate_nutrition_scales_and_verifies():
    base = {"calories": 400, "protein_g": 40, "carbohydrates_g": 30, "fat_g": 12}
    scaled = an.calculate_nutrition(base, base_servings=2, requested_servings=3)
    assert scaled["status"] == "verified"
    assert scaled["servings"] == 3
    assert scaled["calories"] == 600.0
    assert scaled["protein_g"] == 60.0


def test_calculate_nutrition_flags_inconsistent_macros():
    bad = {"calories": 2000, "protein_g": 10, "carbohydrates_g": 10, "fat_g": 5}
    checked = an.calculate_nutrition(bad, base_servings=1, requested_servings=1)
    assert checked["status"] == "unverified"


def test_tc09_generate_recipes_with_mocked_provider():
    def fake_provider(payload, timeout=15):
        assert payload["diet_type"] == "high_protein"
        assert payload["allergies"] == ["peanuts"]
        return {
            "recipes": [
                {
                    "title": "High-Protein Chicken Bowl",
                    "servings": payload["servings"],
                    "ingredients": payload["ingredients"],
                    "instructions": ["Cook ingredients", "Serve"],
                    "nutrition": {
                        "calories": 450,
                        "protein_g": 45,
                        "carbohydrates_g": 35,
                        "fat_g": 14,
                    },
                }
            ]
        }

    req = valid_request()
    result = an.generate_recipes(
        ingredients=req["ingredients"],
        diet_type=req["diet_type"],
        allergies=req["allergies"],
        macro_goals=req["macro_goals"],
        servings=req["servings"],
        ai_provider=fake_provider,
    )

    assert result["ok"] is True
    assert len(result["recipes"]) == 1
    assert result["recipes"][0]["nutrition"]["status"] == "verified"


def test_tc12_generate_recipes_handles_timeout():
    def slow_provider(payload, timeout=15):
        raise TimeoutError("AI service timed out")

    result = an.generate_recipes(
        ingredients=["chicken breast"],
        ai_provider=slow_provider,
        timeout_seconds=5,
    )

    assert result["ok"] is False
    assert result["error_type"] == "timeout"
    assert result["recipes"] == []


def test_generate_recipes_rejects_empty_ingredients():
    result = an.generate_recipes(ingredients=[], ai_provider=lambda p, timeout=15: {})
    assert result["ok"] is False
    assert result["error_type"] == "invalid_input"