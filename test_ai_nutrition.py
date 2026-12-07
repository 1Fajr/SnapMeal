from ai_nutrition import (
    validate_recipes_json,
    calculate_nutrition,
    build_recipe_prompt,
    generate_recipes,
)

# Test valid JSON mixed with an incomplete recipe
sample_json = """
{
  "recipes": [
    {
      "title": "Chicken Salad",
      "servings": 2,
      "ingredients": ["chicken breast", "lettuce"],
      "instructions": ["Grill chicken", "Mix with lettuce"]
    },
    {
      "title": "Incomplete Recipe",
      "servings": 1,
      "ingredients": ["egg"]
    }
  ]
}
"""

res_valid = validate_recipes_json(sample_json)
print("JSON Valid Check:", res_valid["valid"], "| Count:", len(res_valid["recipes"]))

# Test broken JSON string
res_broken = validate_recipes_json("{broken json")
print("Broken JSON Check:", res_broken)

# Test nutrition scaling across servings
nutrition = {"calories": 400, "protein_g": 40, "carbohydrates_g": 30, "fat_g": 12}
scaled = calculate_nutrition(nutrition, base_servings=2, requested_servings=3)
print("Scaled Nutrition (3 servings):", scaled)

# Test inconsistent nutrition values flagged as unverified
bad_nutrition = {"calories": 2000, "protein_g": 10, "carbohydrates_g": 10, "fat_g": 5}
checked = calculate_nutrition(bad_nutrition, base_servings=1, requested_servings=1)
print("Unverified Nutrition Check:", checked)

# Test prompt payload construction with dietary constraints
prompt_data = build_recipe_prompt(
    ingredients=["chicken breast", "rice"],
    diet_type="high_protein",
    allergies=["peanuts"],
    macro_goals={"calories": 600, "protein_g": 50},
    servings=2,
)
print("Prompt Payload Check:", prompt_data["diet_type"], prompt_data["allergies"], prompt_data["servings"])

# Test TC-09: recipe generation with constraints and nutrition calculation
def mock_ai_success(payload, timeout=15):
    return {
        "recipes": [
            {
                "title": "High-Protein Chicken Bowl",
                "servings": payload["servings"],
                "ingredients": payload["ingredients"],
                "instructions": ["Cook chicken and rice", "Combine and serve"],
                "nutrition": {
                    "calories": 450,
                    "protein_g": 45,
                    "carbohydrates_g": 35,
                    "fat_g": 14,
                },
            }
        ]
    }

tc09_res = generate_recipes(
    ingredients=["chicken breast", "rice"],
    diet_type="high_protein",
    allergies=["peanuts"],
    servings=2,
    ai_provider=mock_ai_success,
)
print("TC-09 Check:", tc09_res["ok"], "| Recipes Count:", len(tc09_res["recipes"]))

# Test TC-12: AI provider timeout handling
def mock_ai_timeout(payload, timeout=15):
    raise TimeoutError("AI service timed out")

tc12_res = generate_recipes(
    ingredients=["chicken breast"],
    ai_provider=mock_ai_timeout,
    timeout_seconds=5,
)
print("TC-12 Check:", tc12_res["ok"], "| Error Type:", tc12_res["error_type"])