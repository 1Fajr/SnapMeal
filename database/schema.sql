-- SnapMeal_DB schema (PostgreSQL), based on SDD Section 6 (Data Design).
-- Run:  psql -U postgres -c "CREATE DATABASE snapmeal_db;"
--       psql -U postgres -d snapmeal_db -f schema.sql

DROP TABLE IF EXISTS meal_history, saved_recipes, recipe_nutrition, recipe_ingredients,
    recipes, user_ingredients, ingredient_scans, ingredients, user_allergies, users CASCADE;

CREATE TABLE users (
    user_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username           VARCHAR(50)  NOT NULL,
    email              VARCHAR(255) NOT NULL UNIQUE,
    password_hash      VARCHAR(255) NOT NULL,          -- never store plaintext passwords
    diet_type          VARCHAR(50),
    daily_calorie_goal NUMERIC(8,2) CHECK (daily_calorie_goal >= 0),
    daily_protein_goal NUMERIC(8,2) CHECK (daily_protein_goal >= 0),
    daily_carbs_goal   NUMERIC(8,2) CHECK (daily_carbs_goal   >= 0),
    daily_fat_goal     NUMERIC(8,2) CHECK (daily_fat_goal     >= 0),
    created_at         TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE user_allergies (
    user_id      BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    allergy_name VARCHAR(100) NOT NULL,
    PRIMARY KEY (user_id, allergy_name)
);

CREATE TABLE ingredients (
    ingredient_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(120) NOT NULL UNIQUE,
    category      VARCHAR(80)
);

CREATE TABLE ingredient_scans (
    scan_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    image_path  TEXT,
    scan_status VARCHAR(30) NOT NULL
        CHECK (scan_status IN ('completed','failed','low_confidence','pending')),
    scanned_at  TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE user_ingredients (
    user_ingredient_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    ingredient_id BIGINT NOT NULL REFERENCES ingredients(ingredient_id),
    scan_id       BIGINT REFERENCES ingredient_scans(scan_id) ON DELETE SET NULL,
    quantity      NUMERIC(10,2) CHECK (quantity >= 0),
    unit          VARCHAR(30),
    input_source  VARCHAR(20) NOT NULL DEFAULT 'manual'
        CHECK (input_source IN ('manual','camera')),
    added_at      TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE recipes (
    recipe_id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_for_user_id BIGINT REFERENCES users(user_id) ON DELETE SET NULL,
    title               VARCHAR(200) NOT NULL,
    instructions        TEXT NOT NULL,
    prep_time_minutes   INTEGER CHECK (prep_time_minutes >= 0),
    servings            NUMERIC(5,2) NOT NULL DEFAULT 1 CHECK (servings > 0),
    created_at          TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE recipe_ingredients (
    recipe_id     BIGINT NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    ingredient_id BIGINT NOT NULL REFERENCES ingredients(ingredient_id),
    quantity      NUMERIC(10,2) CHECK (quantity >= 0),
    unit          VARCHAR(30),
    is_optional   BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (recipe_id, ingredient_id)
);

CREATE TABLE recipe_nutrition (
    recipe_id       BIGINT PRIMARY KEY REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    calories        NUMERIC(10,2) NOT NULL CHECK (calories        >= 0),
    protein_g       NUMERIC(10,2) NOT NULL CHECK (protein_g       >= 0),
    carbohydrates_g NUMERIC(10,2) NOT NULL CHECK (carbohydrates_g >= 0),
    fat_g           NUMERIC(10,2) NOT NULL CHECK (fat_g           >= 0)
);

CREATE TABLE saved_recipes (
    user_id   BIGINT NOT NULL REFERENCES users(user_id)     ON DELETE CASCADE,
    recipe_id BIGINT NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    saved_at  TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, recipe_id)
);

CREATE TABLE meal_history (
    history_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      BIGINT NOT NULL REFERENCES users(user_id)     ON DELETE CASCADE,
    recipe_id    BIGINT NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    generated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Indexes on foreign keys / common lookups
CREATE INDEX idx_scans_user          ON ingredient_scans(user_id);
CREATE INDEX idx_user_ingr_user      ON user_ingredients(user_id);
CREATE INDEX idx_recipes_user        ON recipes(created_for_user_id);
CREATE INDEX idx_recipe_ingr_ingr    ON recipe_ingredients(ingredient_id);
CREATE INDEX idx_saved_recipe        ON saved_recipes(recipe_id);
CREATE INDEX idx_history_user_time   ON meal_history(user_id, generated_at DESC);
