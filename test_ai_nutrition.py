from ai_nutrition import validate_recipes_json, calculate_nutrition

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