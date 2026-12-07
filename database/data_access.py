"""SnapMeal Data Access Layer (SDD 5.x): ALL SQL lives here.

Backend modules call these functions; nobody else writes SQL.
Every query is parameterized (%s placeholders) to prevent SQL injection.

Setup:  pip install "psycopg[binary]"
        optional: set DATABASE_URL (default connects to local snapmeal_db as your OS user, e.g. Homebrew on Mac)
Usage:  with get_connection() as conn:
            user_id = create_user(conn, "mayar", "m@x.com", password_hash)
"""
import os
import psycopg
from psycopg.rows import dict_row


def get_connection():
    url = os.environ.get("DATABASE_URL", "postgresql://localhost/snapmeal_db")
    # `with` on a connection commits on success and rolls back on error.
    return psycopg.connect(url, row_factory=dict_row)


# ---------- Users & profile ----------
def create_user(conn, username, email, password_hash, diet_type=None,
                calories=None, protein=None, carbs=None, fat=None):
    row = conn.execute(
        """INSERT INTO users (username, email, password_hash, diet_type,
                              daily_calorie_goal, daily_protein_goal, daily_carbs_goal, daily_fat_goal)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING user_id""",
        (username, email, password_hash, diet_type, calories, protein, carbs, fat)).fetchone()
    return row["user_id"]

def get_user_by_email(conn, email):
    return conn.execute("SELECT * FROM users WHERE email = %s", (email,)).fetchone()

def get_user_by_id(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE user_id = %s", (user_id,)).fetchone()

def update_username(conn, user_id, username):
    conn.execute("UPDATE users SET username=%s WHERE user_id=%s", (username, user_id))

def update_user_profile(conn, user_id, diet_type, calories, protein, carbs, fat):
    conn.execute(
        """UPDATE users SET diet_type=%s, daily_calorie_goal=%s, daily_protein_goal=%s,
                  daily_carbs_goal=%s, daily_fat_goal=%s WHERE user_id=%s""",
        (diet_type, calories, protein, carbs, fat, user_id))


# ---------- Allergies ----------
def add_allergy(conn, user_id, allergy_name):
    conn.execute("INSERT INTO user_allergies (user_id, allergy_name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                 (user_id, allergy_name.strip().lower()))

def remove_allergy(conn, user_id, allergy_name):
    conn.execute("DELETE FROM user_allergies WHERE user_id=%s AND allergy_name=%s",
                 (user_id, allergy_name.strip().lower()))

def get_allergies(conn, user_id):
    rows = conn.execute("SELECT allergy_name FROM user_allergies WHERE user_id=%s", (user_id,)).fetchall()
    return [r["allergy_name"] for r in rows]


# ---------- Ingredients, scans, pantry ----------
def get_or_create_ingredient(conn, name, category=None):
    name = name.strip().lower()
    row = conn.execute(
        """INSERT INTO ingredients (name, category) VALUES (%s,%s)
           ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
           RETURNING ingredient_id""", (name, category)).fetchone()
    return row["ingredient_id"]

def search_ingredients(conn, text, limit=20):
    return conn.execute("SELECT * FROM ingredients WHERE name ILIKE %s ORDER BY name LIMIT %s",
                        (f"%{text}%", limit)).fetchall()

def create_scan(conn, user_id, image_path, status="pending"):
    return conn.execute(
        "INSERT INTO ingredient_scans (user_id, image_path, scan_status) VALUES (%s,%s,%s) RETURNING scan_id",
        (user_id, image_path, status)).fetchone()["scan_id"]

def update_scan_status(conn, scan_id, status):
    conn.execute("UPDATE ingredient_scans SET scan_status=%s WHERE scan_id=%s", (status, scan_id))

def add_user_ingredient(conn, user_id, ingredient_id, quantity=None, unit=None,
                        input_source="manual", scan_id=None):
    return conn.execute(
        """INSERT INTO user_ingredients (user_id, ingredient_id, scan_id, quantity, unit, input_source)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING user_ingredient_id""",
        (user_id, ingredient_id, scan_id, quantity, unit, input_source)).fetchone()["user_ingredient_id"]

def get_user_ingredients(conn, user_id):
    return conn.execute(
        """SELECT ui.user_ingredient_id, i.ingredient_id, i.name, i.category,
                  ui.quantity, ui.unit, ui.input_source
           FROM user_ingredients ui JOIN ingredients i USING (ingredient_id)
           WHERE ui.user_id=%s ORDER BY ui.added_at""", (user_id,)).fetchall()

def remove_user_ingredient(conn, user_id, user_ingredient_id):
    conn.execute("DELETE FROM user_ingredients WHERE user_id=%s AND user_ingredient_id=%s",
                 (user_id, user_ingredient_id))


# ---------- Recipes & nutrition ----------
def create_recipe(conn, user_id, title, instructions, prep_time, servings, ingredients, nutrition):
    """ingredients: [(ingredient_id, quantity, unit, is_optional), ...]
       nutrition: dict(calories, protein_g, carbohydrates_g, fat_g). One transaction."""
    rid = conn.execute(
        """INSERT INTO recipes (created_for_user_id, title, instructions, prep_time_minutes, servings)
           VALUES (%s,%s,%s,%s,%s) RETURNING recipe_id""",
        (user_id, title, instructions, prep_time, servings)).fetchone()["recipe_id"]
    for ing_id, qty, unit, optional in ingredients:
        conn.execute(
            """INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity, unit, is_optional)
               VALUES (%s,%s,%s,%s,%s)""", (rid, ing_id, qty, unit, optional))
    conn.execute(
        """INSERT INTO recipe_nutrition (recipe_id, calories, protein_g, carbohydrates_g, fat_g)
           VALUES (%s,%s,%s,%s,%s)""",
        (rid, nutrition["calories"], nutrition["protein_g"], nutrition["carbohydrates_g"], nutrition["fat_g"]))
    return rid

def get_recipe(conn, recipe_id):
    recipe = conn.execute(
        """SELECT r.*, n.calories, n.protein_g, n.carbohydrates_g, n.fat_g
           FROM recipes r LEFT JOIN recipe_nutrition n USING (recipe_id) WHERE r.recipe_id=%s""",
        (recipe_id,)).fetchone()
    if recipe:
        recipe["ingredients"] = conn.execute(
            """SELECT i.ingredient_id, i.name, i.category, ri.quantity, ri.unit, ri.is_optional
               FROM recipe_ingredients ri JOIN ingredients i USING (ingredient_id)
               WHERE ri.recipe_id=%s ORDER BY i.name""", (recipe_id,)).fetchall()
    return recipe

def update_recipe_servings_and_nutrition(conn, recipe_id, servings, nutrition):
    """Backend computes the new values (Nutrition Calculator); the DAL only stores them."""
    conn.execute("UPDATE recipes SET servings=%s WHERE recipe_id=%s", (servings, recipe_id))
    conn.execute(
        """UPDATE recipe_nutrition SET calories=%s, protein_g=%s, carbohydrates_g=%s, fat_g=%s
           WHERE recipe_id=%s""",
        (nutrition["calories"], nutrition["protein_g"], nutrition["carbohydrates_g"],
         nutrition["fat_g"], recipe_id))

def recipe_contains_allergen(conn, recipe_id, user_id):
    """True if any recipe ingredient name/category matches one of the user's allergies.
    Simple text match (e.g. "peanuts" matches "peanut butter"). The schema has no allergen->ingredient
    mapping, so allergens like "gluten" are NOT detected from "pasta"; extend with a mapping if needed."""
    row = conn.execute(
        """SELECT EXISTS (
               SELECT 1 FROM recipe_ingredients ri
               JOIN ingredients i USING (ingredient_id)
               JOIN user_allergies ua ON ua.user_id=%s
                    AND (i.name ILIKE '%%' || rtrim(ua.allergy_name, 's') || '%%' OR i.category ILIKE ua.allergy_name)
               WHERE ri.recipe_id=%s) AS found""", (user_id, recipe_id)).fetchone()
    return row["found"]


# ---------- Favorites & history ----------
def save_recipe(conn, user_id, recipe_id):
    conn.execute("INSERT INTO saved_recipes (user_id, recipe_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                 (user_id, recipe_id))

def unsave_recipe(conn, user_id, recipe_id):
    conn.execute("DELETE FROM saved_recipes WHERE user_id=%s AND recipe_id=%s", (user_id, recipe_id))

def get_saved_recipes(conn, user_id):
    return conn.execute(
        """SELECT r.recipe_id, r.title, r.prep_time_minutes, s.saved_at
           FROM saved_recipes s JOIN recipes r USING (recipe_id)
           WHERE s.user_id=%s ORDER BY s.saved_at DESC""", (user_id,)).fetchall()

def add_meal_history(conn, user_id, recipe_id):
    return conn.execute(
        "INSERT INTO meal_history (user_id, recipe_id) VALUES (%s,%s) RETURNING history_id",
        (user_id, recipe_id)).fetchone()["history_id"]

def get_meal_history(conn, user_id, limit=50):
    return conn.execute(
        """SELECT h.history_id, r.recipe_id, r.title, h.generated_at
           FROM meal_history h JOIN recipes r USING (recipe_id)
           WHERE h.user_id=%s ORDER BY h.generated_at DESC LIMIT %s""", (user_id, limit)).fetchall()
