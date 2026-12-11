"""SnapMeal Data Access Layer (SDD 5.x): ALL SQL lives here.

Backend modules call these functions; nobody else writes SQL.
Every query is parameterized (%s placeholders for PostgreSQL, adapted cleanly for local SQLite).

Setup:  pip install "psycopg[binary]"
        optional: set DATABASE_URL (default connects to local snapmeal_db; falls back to SQLite if unreachable)
Usage:  with get_connection() as conn:
            user_id = create_user(conn, "mayar", "m@x.com", password_hash)
"""
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

LOCAL_DB_PATH = Path(__file__).resolve().parent / "snapmeal_local.db"
RECIPES_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "recipes.json"


def _load_initial_recipes() -> List[Dict[str, Any]]:
    """Load recipes from data/recipes.json if present."""
    if not RECIPES_JSON_PATH.exists():
        return []

    raw_data = json.loads(RECIPES_JSON_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw_data, list):
        return []

    normalized: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_data, start=1):
        if not isinstance(item, dict) or not item.get("title"):
            continue

        inst = item.get("instructions", "")
        if isinstance(inst, list):
            inst = "\n".join(f"{i + 1}. {step}" for i, step in enumerate(inst))
        else:
            inst = str(inst)

        ings: List[tuple] = []
        for ing in item.get("ingredients", []):
            if isinstance(ing, dict):
                name = str(ing.get("name", "")).strip().lower()
                if name:
                    ings.append((
                        name,
                        ing.get("quantity"),
                        ing.get("unit"),
                        bool(ing.get("is_optional", False)),
                    ))
            elif isinstance(ing, (list, tuple)) and len(ing) >= 1:
                name = str(ing[0]).strip().lower()
                if name:
                    ings.append((
                        name,
                        ing[1] if len(ing) > 1 else None,
                        ing[2] if len(ing) > 2 else None,
                        bool(ing[3]) if len(ing) > 3 else False,
                    ))

        nut = item.get("nutrition") or {}
        normalized.append({
            "recipe_id": item.get("recipe_id", idx),
            "created_for_user_id": item.get("created_for_user_id"),
            "title": str(item["title"]),
            "instructions": inst,
            "prep_time_minutes": item.get("prep_time_minutes"),
            "servings": item.get("servings", 1),
            "ingredients": ings,
            "nutrition": {
                "calories": nut.get("calories", 0),
                "protein_g": nut.get("protein_g", 0),
                "carbohydrates_g": nut.get("carbohydrates_g", 0),
                "fat_g": nut.get("fat_g", 0),
            },
        })

    return normalized


class _SQLiteCompatCursor:
    def __init__(self, cur: sqlite3.Cursor):
        self._cur = cur

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(r) for r in self._cur.fetchall()]


class _SQLiteCompatConnection:
    def __init__(self, db_path: Path = LOCAL_DB_PATH):
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema_and_seed()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        self._conn.close()

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    def execute(self, sql: str, params=()):
        q = sql.replace("%s", "?")
        if "ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name" in q:
            q = q.replace(
                "ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name",
                "ON CONFLICT(name) DO UPDATE SET name = excluded.name",
            )
        cur = self._conn.execute(q, params)
        return _SQLiteCompatCursor(cur)

    def _init_schema_and_seed(self):
        c = self._conn.cursor()
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                diet_type TEXT,
                daily_calorie_goal REAL,
                daily_protein_goal REAL,
                daily_carbs_goal REAL,
                daily_fat_goal REAL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS user_allergies (
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                allergy_name TEXT NOT NULL,
                PRIMARY KEY (user_id, allergy_name)
            );

            CREATE TABLE IF NOT EXISTS ingredients (
                ingredient_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                category TEXT
            );

            CREATE TABLE IF NOT EXISTS ingredient_scans (
                scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                image_path TEXT,
                scan_status TEXT NOT NULL DEFAULT 'pending',
                scanned_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS user_ingredients (
                user_ingredient_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id),
                scan_id INTEGER REFERENCES ingredient_scans(scan_id) ON DELETE SET NULL,
                quantity REAL,
                unit TEXT,
                input_source TEXT NOT NULL DEFAULT 'manual',
                added_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS recipes (
                recipe_id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_for_user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                instructions TEXT NOT NULL,
                prep_time_minutes INTEGER,
                servings REAL NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS recipe_ingredients (
                recipe_id INTEGER NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
                ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id),
                quantity REAL,
                unit TEXT,
                is_optional INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (recipe_id, ingredient_id)
            );

            CREATE TABLE IF NOT EXISTS recipe_nutrition (
                recipe_id INTEGER PRIMARY KEY REFERENCES recipes(recipe_id) ON DELETE CASCADE,
                calories REAL NOT NULL,
                protein_g REAL NOT NULL,
                carbohydrates_g REAL NOT NULL,
                fat_g REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS saved_recipes (
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                recipe_id INTEGER NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
                saved_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, recipe_id)
            );

            CREATE TABLE IF NOT EXISTS meal_history (
                history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                recipe_id INTEGER NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
                generated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        existing_recipes = c.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
        if existing_recipes == 0:
            users_seed = [
                (1, "test_user1", "user1@example.com", "PLACEHOLDER_HASH_1", "balanced", 2000, 100, 250, 65),
                (2, "test_user2", "user2@example.com", "PLACEHOLDER_HASH_2", "low_carb", 1800, 130, 100, 90),
                (3, "test_user3", "user3@example.com", "PLACEHOLDER_HASH_3", "vegetarian", 2200, 80, 300, 70),
            ]
            c.executemany(
                """INSERT OR IGNORE INTO users
                   (user_id, username, email, password_hash, diet_type,
                    daily_calorie_goal, daily_protein_goal, daily_carbs_goal, daily_fat_goal)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                users_seed,
            )

            for rec in _load_initial_recipes():
                for ing_name, _, _, _ in rec["ingredients"]:
                    c.execute(
                        "INSERT OR IGNORE INTO ingredients (name, category) VALUES (?, ?)",
                        (ing_name, None),
                    )
                c.execute(
                    """INSERT OR IGNORE INTO recipes
                       (recipe_id, created_for_user_id, title, instructions, prep_time_minutes, servings)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        rec["recipe_id"],
                        rec["created_for_user_id"],
                        rec["title"],
                        rec["instructions"],
                        rec["prep_time_minutes"],
                        rec["servings"],
                    ),
                )
                nut = rec["nutrition"]
                c.execute(
                    """INSERT OR IGNORE INTO recipe_nutrition
                       (recipe_id, calories, protein_g, carbohydrates_g, fat_g)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        rec["recipe_id"],
                        nut["calories"],
                        nut["protein_g"],
                        nut["carbohydrates_g"],
                        nut["fat_g"],
                    ),
                )
                for ing_name, qty, unit, is_opt in rec["ingredients"]:
                    ing_row = c.execute(
                        "SELECT ingredient_id FROM ingredients WHERE name = ?",
                        (ing_name,),
                    ).fetchone()
                    if ing_row:
                        c.execute(
                            """INSERT OR IGNORE INTO recipe_ingredients
                               (recipe_id, ingredient_id, quantity, unit, is_optional)
                               VALUES (?, ?, ?, ?, ?)""",
                            (
                                rec["recipe_id"],
                                ing_row["ingredient_id"],
                                qty,
                                unit,
                                int(bool(is_opt)),
                            ),
                        )

        self._conn.commit()


def get_connection():
    """Connect to PostgreSQL when available; otherwise fall back to local SQLite."""
    url = os.environ.get("DATABASE_URL", "").strip()
    target_url = url if url else "postgresql://localhost/snapmeal_db"
    try:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(target_url, row_factory=dict_row)
    except Exception:
        return _SQLiteCompatConnection()


# ---------- Users & profile ----------
def create_user(conn, username, email, password_hash, diet_type=None,
                calories=None, protein=None, carbs=None, fat=None):
    if isinstance(conn, _SQLiteCompatConnection):
        cur = conn.execute(
            """INSERT INTO users (username, email, password_hash, diet_type,
                                  daily_calorie_goal, daily_protein_goal, daily_carbs_goal, daily_fat_goal)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (username, email, password_hash, diet_type, calories, protein, carbs, fat),
        )
        return cur._cur.lastrowid
    row = conn.execute(
        """INSERT INTO users (username, email, password_hash, diet_type,
                              daily_calorie_goal, daily_protein_goal, daily_carbs_goal, daily_fat_goal)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING user_id""",
        (username, email, password_hash, diet_type, calories, protein, carbs, fat),
    ).fetchone()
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
        (diet_type, calories, protein, carbs, fat, user_id),
    )


# ---------- Allergies ----------
def add_allergy(conn, user_id, allergy_name):
    conn.execute(
        "INSERT INTO user_allergies (user_id, allergy_name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
        (user_id, allergy_name.strip().lower()),
    )


def remove_allergy(conn, user_id, allergy_name):
    conn.execute(
        "DELETE FROM user_allergies WHERE user_id=%s AND allergy_name=%s",
        (user_id, allergy_name.strip().lower()),
    )


def get_allergies(conn, user_id):
    rows = conn.execute(
        "SELECT allergy_name FROM user_allergies WHERE user_id=%s",
        (user_id,),
    ).fetchall()
    return [r["allergy_name"] for r in rows]


# ---------- Ingredients, scans, pantry ----------
def get_or_create_ingredient(conn, name, category=None):
    name = name.strip().lower()
    if isinstance(conn, _SQLiteCompatConnection):
        conn.execute(
            "INSERT OR IGNORE INTO ingredients (name, category) VALUES (%s, %s)",
            (name, category),
        )
        row = conn.execute(
            "SELECT ingredient_id FROM ingredients WHERE name = %s",
            (name,),
        ).fetchone()
        return row["ingredient_id"]
    row = conn.execute(
        """INSERT INTO ingredients (name, category) VALUES (%s,%s)
           ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
           RETURNING ingredient_id""",
        (name, category),
    ).fetchone()
    return row["ingredient_id"]


def search_ingredients(conn, text, limit=20):
    if isinstance(conn, _SQLiteCompatConnection):
        return conn.execute(
            "SELECT * FROM ingredients WHERE LOWER(name) LIKE LOWER(%s) ORDER BY name LIMIT %s",
            (f"%{text}%", limit),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM ingredients WHERE name ILIKE %s ORDER BY name LIMIT %s",
        (f"%{text}%", limit),
    ).fetchall()


def create_scan(conn, user_id, image_path, status="pending"):
    if isinstance(conn, _SQLiteCompatConnection):
        cur = conn.execute(
            "INSERT INTO ingredient_scans (user_id, image_path, scan_status) VALUES (%s,%s,%s)",
            (user_id, image_path, status),
        )
        return cur._cur.lastrowid
    return conn.execute(
        "INSERT INTO ingredient_scans (user_id, image_path, scan_status) VALUES (%s,%s,%s) RETURNING scan_id",
        (user_id, image_path, status),
    ).fetchone()["scan_id"]


def update_scan_status(conn, scan_id, status):
    conn.execute("UPDATE ingredient_scans SET scan_status=%s WHERE scan_id=%s", (status, scan_id))


def add_user_ingredient(conn, user_id, ingredient_id, quantity=None, unit=None,
                        input_source="manual", scan_id=None):
    if isinstance(conn, _SQLiteCompatConnection):
        cur = conn.execute(
            """INSERT INTO user_ingredients (user_id, ingredient_id, scan_id, quantity, unit, input_source)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (user_id, ingredient_id, scan_id, quantity, unit, input_source),
        )
        return cur._cur.lastrowid
    return conn.execute(
        """INSERT INTO user_ingredients (user_id, ingredient_id, scan_id, quantity, unit, input_source)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING user_ingredient_id""",
        (user_id, ingredient_id, scan_id, quantity, unit, input_source),
    ).fetchone()["user_ingredient_id"]


def get_user_ingredients(conn, user_id):
    return conn.execute(
        """SELECT ui.user_ingredient_id, i.ingredient_id, i.name, i.category,
                  ui.quantity, ui.unit, ui.input_source
           FROM user_ingredients ui JOIN ingredients i USING (ingredient_id)
           WHERE ui.user_id=%s ORDER BY ui.added_at""",
        (user_id,),
    ).fetchall()


def remove_user_ingredient(conn, user_id, user_ingredient_id):
    conn.execute(
        "DELETE FROM user_ingredients WHERE user_id=%s AND user_ingredient_id=%s",
        (user_id, user_ingredient_id),
    )


# ---------- Recipes & nutrition ----------
def create_recipe(conn, user_id, title, instructions, prep_time, servings, ingredients, nutrition):
    """ingredients: [(ingredient_id, quantity, unit, is_optional), ...]
       nutrition: dict(calories, protein_g, carbohydrates_g, fat_g). One transaction."""
    if isinstance(conn, _SQLiteCompatConnection):
        cur = conn.execute(
            """INSERT INTO recipes (created_for_user_id, title, instructions, prep_time_minutes, servings)
               VALUES (%s,%s,%s,%s,%s)""",
            (user_id, title, instructions, prep_time, servings),
        )
        rid = cur._cur.lastrowid
    else:
        rid = conn.execute(
            """INSERT INTO recipes (created_for_user_id, title, instructions, prep_time_minutes, servings)
               VALUES (%s,%s,%s,%s,%s) RETURNING recipe_id""",
            (user_id, title, instructions, prep_time, servings),
        ).fetchone()["recipe_id"]

    for ing_id, qty, unit, optional in ingredients:
        conn.execute(
            """INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity, unit, is_optional)
               VALUES (%s,%s,%s,%s,%s)""",
            (rid, ing_id, qty, unit, int(bool(optional)) if isinstance(conn, _SQLiteCompatConnection) else optional),
        )
    conn.execute(
        """INSERT INTO recipe_nutrition (recipe_id, calories, protein_g, carbohydrates_g, fat_g)
           VALUES (%s,%s,%s,%s,%s)""",
        (
            rid,
            nutrition["calories"],
            nutrition["protein_g"],
            nutrition["carbohydrates_g"],
            nutrition["fat_g"],
        ),
    )
    return rid


def get_recipe(conn, recipe_id):
    recipe = conn.execute(
        """SELECT r.*, n.calories, n.protein_g, n.carbohydrates_g, n.fat_g
           FROM recipes r LEFT JOIN recipe_nutrition n USING (recipe_id) WHERE r.recipe_id=%s""",
        (recipe_id,),
    ).fetchone()
    if recipe:
        recipe["ingredients"] = conn.execute(
            """SELECT i.ingredient_id, i.name, i.category, ri.quantity, ri.unit, ri.is_optional
               FROM recipe_ingredients ri JOIN ingredients i USING (ingredient_id)
               WHERE ri.recipe_id=%s ORDER BY i.name""",
            (recipe_id,),
        ).fetchall()
    return recipe


def get_all_recipes(conn) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """SELECT r.*, n.calories, n.protein_g, n.carbohydrates_g, n.fat_g
           FROM recipes r LEFT JOIN recipe_nutrition n USING (recipe_id)
           ORDER BY r.recipe_id"""
    ).fetchall()
    result = []
    for rec in rows:
        item = dict(rec)
        item["ingredients"] = conn.execute(
            """SELECT i.ingredient_id, i.name, i.category, ri.quantity, ri.unit, ri.is_optional
               FROM recipe_ingredients ri JOIN ingredients i USING (ingredient_id)
               WHERE ri.recipe_id=%s ORDER BY i.name""",
            (rec["recipe_id"],),
        ).fetchall()
        result.append(item)
    return result


def search_recipes_by_ingredients(conn, ingredients: List[str]) -> List[Dict[str, Any]]:
    selected = {str(x).strip().lower() for x in (ingredients or []) if str(x).strip()}
    if not selected:
        return []

    matched = []
    for rec in get_all_recipes(conn):
        rec_names = {str(i.get("name", "")).strip().lower() for i in rec.get("ingredients", [])}
        overlap = len(selected & rec_names)
        if overlap > 0:
            item = dict(rec)
            item["matched_count"] = overlap
            matched.append(item)

    matched.sort(key=lambda r: (-r["matched_count"], r["recipe_id"]))
    return matched


def update_recipe_servings_and_nutrition(conn, recipe_id, servings, nutrition):
    """Backend computes the new values (Nutrition Calculator); the DAL only stores them."""
    conn.execute("UPDATE recipes SET servings=%s WHERE recipe_id=%s", (servings, recipe_id))
    conn.execute(
        """UPDATE recipe_nutrition SET calories=%s, protein_g=%s, carbohydrates_g=%s, fat_g=%s
           WHERE recipe_id=%s""",
        (
            nutrition["calories"],
            nutrition["protein_g"],
            nutrition["carbohydrates_g"],
            nutrition["fat_g"],
            recipe_id,
        ),
    )


def recipe_contains_allergen(conn, recipe_id, user_id):
    if isinstance(conn, _SQLiteCompatConnection):
        row = conn.execute(
            """SELECT EXISTS (
                   SELECT 1 FROM recipe_ingredients ri
                   JOIN ingredients i ON i.ingredient_id = ri.ingredient_id
                   JOIN user_allergies ua ON ua.user_id = %s
                        AND (LOWER(i.name) LIKE '%%' || LOWER(RTRIM(ua.allergy_name, 's')) || '%%'
                             OR LOWER(COALESCE(i.category, '')) LIKE LOWER(ua.allergy_name))
                   WHERE ri.recipe_id = %s) AS found""",
            (user_id, recipe_id),
        ).fetchone()
        return bool(row["found"]) if row else False

    row = conn.execute(
        """SELECT EXISTS (
               SELECT 1 FROM recipe_ingredients ri
               JOIN ingredients i USING (ingredient_id)
               JOIN user_allergies ua ON ua.user_id=%s
                    AND (i.name ILIKE '%%' || rtrim(ua.allergy_name, 's') || '%%' OR i.category ILIKE ua.allergy_name)
               WHERE ri.recipe_id=%s) AS found""",
        (user_id, recipe_id),
    ).fetchone()
    return row["found"]


# ---------- Favorites & history ----------
def save_recipe(conn, user_id, recipe_id):
    conn.execute(
        "INSERT INTO saved_recipes (user_id, recipe_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
        (user_id, recipe_id),
    )


def unsave_recipe(conn, user_id, recipe_id):
    conn.execute(
        "DELETE FROM saved_recipes WHERE user_id=%s AND recipe_id=%s",
        (user_id, recipe_id),
    )


def get_saved_recipes(conn, user_id):
    return conn.execute(
        """SELECT r.recipe_id, r.title, r.prep_time_minutes, s.saved_at
           FROM saved_recipes s JOIN recipes r USING (recipe_id)
           WHERE s.user_id=%s ORDER BY s.saved_at DESC""",
        (user_id,),
    ).fetchall()


def add_meal_history(conn, user_id, recipe_id):
    if isinstance(conn, _SQLiteCompatConnection):
        cur = conn.execute(
            "INSERT INTO meal_history (user_id, recipe_id) VALUES (%s,%s)",
            (user_id, recipe_id),
        )
        return cur._cur.lastrowid
    return conn.execute(
        "INSERT INTO meal_history (user_id, recipe_id) VALUES (%s,%s) RETURNING history_id",
        (user_id, recipe_id),
    ).fetchone()["history_id"]


def get_meal_history(conn, user_id, limit=50):
    return conn.execute(
        """SELECT h.history_id, r.recipe_id, r.title, h.generated_at
           FROM meal_history h JOIN recipes r USING (recipe_id)
           WHERE h.user_id=%s ORDER BY h.generated_at DESC LIMIT %s""",
        (user_id, limit),
    ).fetchall()