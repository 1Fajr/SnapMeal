"""
Tests for the AI Recommendation module (SDD 5.6): generate_recipes() in ai_nutrition.py.

Run:  python -m pytest test_ai_recommendation.py -v

Tests named tc09 ... tc12 are the STS test cases TC-09 to TC-12.
The AI service is replaced by small mock functions, so every run gives the same output
and no internet connection or API key is needed.
"""
import json

from ai_nutrition import generate_recipes
from goal_matching import match_recipes


def make_recipe(title, ingredients, nutrition=None, servings=1, **overrides):
    recipe = {
        "title": title,
        "servings": servings,
        "ingredients": ingredients,
        "instructions": ["Prepare the ingredients", "Cook and serve"],
    }
    if nutrition:
        recipe["nutrition"] = nutrition
    recipe.update(overrides)
    return recipe


# ---------------------------------------------------------------- STS cases
def test_tc09_generate_recipes_from_valid_ingredient_list():
    sent = {}

    def mock_ai(payload, timeout=15):
        sent.update(payload)
        return {"recipes": [
            make_recipe("Chicken Rice Bowl", payload["ingredients"],
                        {"calories": 650, "protein_g": 48, "carbohydrates_g": 65, "fat_g": 22}),
        ]}

    result = generate_recipes(
        ingredients=["chicken breast", "rice", "tomato", "onion"],
        diet_type=None, allergies=[], servings=1, ai_provider=mock_ai,
    )

    # the ingredients and user constraints were sent to the AI service
    assert sent["ingredients"] == ["chicken breast", "rice", "tomato", "onion"]
    assert sent["allergies"] == []
    # at least one complete recipe came back
    assert result["ok"] is True
    assert len(result["recipes"]) >= 1
    recipe = result["recipes"][0]
    for field in ("title", "ingredients", "instructions", "servings"):
        assert recipe[field]
    assert recipe["nutrition"]["status"] == "verified"


def test_tc10_recipe_with_missing_field_is_discarded():
    def mock_ai(payload, timeout=15):
        broken = make_recipe("Recipe 2", ["egg"])
        del broken["instructions"]
        return {"recipes": [
            make_recipe("Recipe 1", ["rice"]),
            broken,
            make_recipe("Recipe 3", ["lentils"]),
        ]}

    result = generate_recipes(ingredients=["rice", "egg", "lentils"], ai_provider=mock_ai)

    assert result["ok"] is True
    assert [r["title"] for r in result["recipes"]] == ["Recipe 1", "Recipe 3"]


def test_tc11_malformed_ai_response_does_not_crash():
    def mock_ai(payload, timeout=15):
        return '{"recipes": [{"title": "Chicken Sal'          # truncated text

    result = generate_recipes(ingredients=["chicken breast"], ai_provider=mock_ai)

    assert result["ok"] is False
    assert result["error_type"] == "invalid_ai_response"
    assert result["message"] == "Invalid JSON format"
    assert result["recipes"] == []


def test_tc12_ai_service_timeout_returns_error():
    def mock_ai(payload, timeout=15):
        raise TimeoutError("no response")

    result = generate_recipes(ingredients=["eggs", "cheese", "bread"],
                              ai_provider=mock_ai, timeout_seconds=5)

    assert result["ok"] is False
    assert result["error_type"] == "timeout"
    assert result["message"] == "AI service timed out after 5s"
    assert result["recipes"] == []


def test_tc12_ai_service_down_returns_error():
    def mock_ai(payload, timeout=15):
        raise ConnectionError("service unavailable")

    result = generate_recipes(ingredients=["eggs", "cheese", "bread"], ai_provider=mock_ai)
    assert result["ok"] is False
    assert result["error_type"] == "ai_error"

    no_provider = generate_recipes(ingredients=["eggs"], ai_provider=None)
    assert no_provider["error_type"] == "ai_unavailable"


# ---------------------------------------------------------------- extra checks
def test_empty_ingredient_list_is_rejected_before_calling_ai():
    called = []
    result = generate_recipes(ingredients=["  ", ""], ai_provider=lambda p, timeout=15: called.append(1))
    assert result["error_type"] == "invalid_input"
    assert called == []


def test_ai_response_as_json_string_is_accepted():
    text = json.dumps({"recipes": [make_recipe("Lentil Soup", ["lentils"])]})
    result = generate_recipes(ingredients=["lentils"], ai_provider=lambda p, timeout=15: text)
    assert result["ok"] is True


def test_generated_recipes_flow_into_goal_matching():
    """AI Recommendation -> Goal Matching, the flow in the Generate Recipe sequence diagram."""
    def mock_ai(payload, timeout=15):
        return {"recipes": [
            make_recipe("Peanut Noodles", ["noodles", "peanuts"],
                        {"calories": 700, "protein_g": 20, "carbohydrates_g": 90, "fat_g": 28}),
            make_recipe("Chicken Rice Bowl", ["chicken breast", "rice"],
                        {"calories": 650, "protein_g": 48, "carbohydrates_g": 65, "fat_g": 22}),
        ]}

    generated = generate_recipes(ingredients=["noodles", "peanuts", "chicken breast", "rice"],
                                 allergies=["peanuts"], ai_provider=mock_ai)
    matched = match_recipes(generated["recipes"], allergies=["peanuts"],
                            targets={"calories": 2000, "protein_g": 150,
                                     "carbohydrates_g": 200, "fat_g": 67})

    assert [r["title"] for r in matched["recipes"]] == ["Chicken Rice Bowl"]
    assert matched["recipes"][0]["goal_match"] is True
    assert matched["excluded"][0]["title"] == "Peanut Noodles"
