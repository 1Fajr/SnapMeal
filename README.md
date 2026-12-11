# SnapMeal

AI-powered meal recommendation app. The user enters (or photographs) the ingredients they have, and SnapMeal suggests recipes that fit their dietary goals, allergies and diet type, with calories and macros for each recipe.

The project has two parts:

- **SnapMeal API** (FastAPI, `main.py`): registration and login, user profile, recipe generation, nutrition calculation, recipes and favorites.
- **SnapMeal app** (Streamlit, `app.py`): the user interface. It signs in through the API and shows ingredient input, recipe recommendations, ingredient swaps and favorites.

## Project structure

| File | Module | What it does |
|---|---|---|
| `main.py` | API entry point | Creates the FastAPI app and registers all routers |
| `auth.py` | Backend & Authentication | Register, log in (JWT token), current user |
| `user_profile.py` | User Profile | Name, diet type, daily calorie and macro targets, allergies |
| `goal_matching.py` | Goal Matching | Excludes recipes with allergens or that break the diet type, ranks the rest by closeness to the macro targets |
| `ingredient_input.py` | Ingredient Input | Camera and gallery images, ingredient recognition, search and manual entry |
| `ai_nutrition.py` | AI Recommendation & Nutrition | Generates recipes, validates the AI JSON response, scales nutrition by servings |
| `recipe_details.py`, `favorites.py`, `recipe_routes.py` | Recipe Details & Favorites | Recipe details, favorites and meal history |
| `ingredient_swaps.py` | Ingredient Swaps | Suggests safe substitutes that respect allergies and diet type |
| `database/data_access.py` | Database & Data Access | All SQL queries (PostgreSQL, or a local SQLite file when PostgreSQL is not available) |
| `database/schema.sql`, `database/seed.sql` | Database | PostgreSQL tables and sample data |
| `data/recipes.json` | Database | Recipes loaded into the local SQLite database on first run |
| `app.py` | User interface | Streamlit app |
| `test_*.py` | Tests | PyTest tests for each module |

## Requirements

- Python 3.10 or later
- PostgreSQL (optional). Without it, the app creates and uses `database/snapmeal_local.db` (SQLite) automatically.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `JWT_SECRET_KEY` | Yes | Secret used to sign login tokens |
| `DATABASE_URL` | No | PostgreSQL connection, e.g. `postgresql://localhost/snapmeal_db`. If it cannot connect, SQLite is used |
| `OPENAI_API_KEY` | No | Enables AI recipe generation. Without it, built-in recipe templates are used |
| `SNAPMEAL_API_URL` | No | API address used by the Streamlit app (default `http://127.0.0.1:8004`) |

## Running the app

The API and the user interface run in two terminals.

**Terminal 1: API**

```bash
source venv/bin/activate
export JWT_SECRET_KEY="change-this-secret"      # Windows: set JWT_SECRET_KEY=change-this-secret
uvicorn main:app --port 8004
```

The interactive API documentation is at http://127.0.0.1:8004/docs

**Terminal 2: user interface**

```bash
source venv/bin/activate
streamlit run app.py
```

Open http://localhost:8501, create an account, sign in, add ingredients in **Ingredient Input**, then press **Generate Recipes** in **Recipe Recommendations**. The first image recognition downloads the vision model, so it takes longer.

## Running the tests

```bash
python -m pytest test_goal_matching.py test_user_profile.py test_ai_nutrition.py test_ingredient_swaps.py -v
python database/test_data_access.py
```

The tests use mocked AI responses and an in-memory or local database, so they need no internet connection or API key. The integration tests in `test_ingredient_swaps.py` run only when `TEST_DATABASE_URL` points to a separate PostgreSQL test database; otherwise they are skipped.

## API endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Create an account |
| POST | `/auth/login` | Log in and receive a token |
| GET | `/auth/me` | Current user |
| GET / PUT | `/profile` | View or update the profile |
| POST | `/profile/allergies` | Add an allergy |
| DELETE | `/profile/allergies/{name}` | Remove an allergy |
| GET | `/profile/options` | Allowed diet types and allergy list |
| POST | `/ai-nutrition/recipes/generate` | Generate recipes from ingredients |
| POST | `/ai-nutrition/nutrition/calculate` | Scale nutrition to a number of servings |
| GET | `/recipes/{recipe_id}` | Recipe details |
| GET / POST / DELETE | `/favorites`, `/favorites/{recipe_id}` | List, save or remove favorites |
| GET | `/meal-history` | Meal history |

All endpoints except register and login need the header `Authorization: Bearer <token>`.
