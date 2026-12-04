-- Dummy test data for SnapMeal_DB. Password hashes are placeholders, NOT real hashes.
INSERT INTO users (username, email, password_hash, diet_type, daily_calorie_goal, daily_protein_goal, daily_carbs_goal, daily_fat_goal) VALUES
 ('test_user1', 'user1@example.com', 'PLACEHOLDER_HASH_1', 'balanced',  2000, 100, 250, 65),
 ('test_user2', 'user2@example.com', 'PLACEHOLDER_HASH_2', 'low_carb',  1800, 130, 100, 90),
 ('test_user3', 'user3@example.com', 'PLACEHOLDER_HASH_3', 'vegetarian',2200,  80, 300, 70);

INSERT INTO user_allergies VALUES (1,'peanuts'), (2,'dairy'), (2,'gluten'), (3,'eggs');

INSERT INTO ingredients (name, category) VALUES
 ('chicken breast','meat'), ('rice','grain'), ('tomato','vegetable'), ('onion','vegetable'),
 ('spinach','vegetable'), ('egg','dairy_eggs'), ('milk','dairy'), ('almond milk','plant_milk'),
 ('olive oil','oil'), ('pasta','grain'), ('cheese','dairy'), ('lentils','legume'),
 ('peanut butter','nuts'), ('salmon','fish'), ('potato','vegetable');

INSERT INTO ingredient_scans (user_id, image_path, scan_status) VALUES
 (1, 'uploads/scan_001.jpg', 'completed'),
 (2, 'uploads/scan_002.jpg', 'low_confidence'),
 (3, 'uploads/scan_003.jpg', 'failed');

INSERT INTO user_ingredients (user_id, ingredient_id, scan_id, quantity, unit, input_source) VALUES
 (1, 1, 1, 300, 'g', 'camera'), (1, 3, 1, 4, 'piece', 'camera'), (1, 2, NULL, 500, 'g', 'manual'),
 (2, 14, NULL, 200, 'g', 'manual'), (3, 12, NULL, 250, 'g', 'manual');

INSERT INTO recipes (created_for_user_id, title, instructions, prep_time_minutes, servings) VALUES
 (1, 'Chicken and Rice Bowl', '1. Cook rice. 2. Grill chicken. 3. Slice tomato. 4. Serve together.', 30, 2),
 (2, 'Baked Salmon with Spinach', '1. Season salmon. 2. Bake 15 min. 3. Saute spinach. 4. Serve.', 25, 1),
 (NULL, 'Lentil Soup', '1. Saute onion. 2. Add lentils and water. 3. Simmer 25 min. 4. Blend.', 40, 4);

INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity, unit, is_optional) VALUES
 (1, 1, 300,'g',FALSE), (1, 2, 200,'g',FALSE), (1, 3, 2,'piece',TRUE),
 (2, 14, 200,'g',FALSE), (2, 5, 100,'g',FALSE), (2, 9, 1,'tbsp',FALSE),
 (3, 12, 250,'g',FALSE), (3, 4, 1,'piece',FALSE), (3, 9, 1,'tbsp',TRUE);

INSERT INTO recipe_nutrition VALUES
 (1, 800, 60, 90, 20), (2, 520, 45, 5, 35), (3, 960, 56, 140, 14);

INSERT INTO saved_recipes (user_id, recipe_id) VALUES (1,1), (1,3), (2,2);
INSERT INTO meal_history (user_id, recipe_id) VALUES (1,1), (1,3), (2,2);
