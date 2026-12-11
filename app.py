from pathlib import Path
from PIL import Image
import streamlit as st
from transformers import pipeline
import os
import requests

from ingredient_input import IngredientInputService

# --- Optional / Safe imports from team modules ---
try:
    from user_profile import ALLERGY_OPTIONS, ALLOWED_DIET_TYPES, clean_allergy, clean_diet_type
except Exception:
    ALLOWED_DIET_TYPES = ["balanced", "vegetarian", "vegan", "halal", "keto", "low_carb"]
    ALLERGY_OPTIONS = ["peanuts", "tree nuts", "milk", "eggs", "gluten", "shellfish", "fish", "soy", "sesame"]
    clean_allergy = lambda x: " ".join(str(x).strip().lower().split())
    clean_diet_type = lambda x: str(x).strip().lower().replace("-", "_").replace(" ", "_") if x else None

try:
    from ingredient_swaps import (
        SWAP_CATALOG,
        diet_ok,
        matches_allergy,
        normalize,
        violates_diet,
    )
    _HAS_SWAPS_MODULE = True
except Exception:
    _HAS_SWAPS_MODULE = False
    SWAP_CATALOG = {}
    normalize = lambda x: " ".join(str(x).strip().lower().split())
    matches_allergy = lambda *args, **kwargs: False
    violates_diet = lambda *args, **kwargs: False
    diet_ok = lambda *args, **kwargs: True

try:
    from goal_matching import match_recipes as _external_match_recipes
    _HAS_GOAL_MATCHING = True
except Exception:
    _HAS_GOAL_MATCHING = False

try:
    from ai_nutrition import calculate_nutrition as _external_calculate_nutrition
    from ai_nutrition import generate_recipes as _external_generate_recipes
    from recipe_details import get_recipe_details as _external_get_recipe_details
    _HAS_BACKEND_RECIPE_MODULES = True
except Exception:
    _HAS_BACKEND_RECIPE_MODULES = False


def _fallback_calculate_nutrition(nutrition_data, base_servings, requested_servings):
    scale = float(requested_servings) / float(base_servings)
    return {
        "status": "verified",
        "servings": requested_servings,
        "calories": round(float(nutrition_data.get("calories", 0)) * scale, 2),
        "protein_g": round(float(nutrition_data.get("protein_g", 0)) * scale, 2),
        "carbohydrates_g": round(float(nutrition_data.get("carbohydrates_g", 0)) * scale, 2),
        "fat_g": round(float(nutrition_data.get("fat_g", 0)) * scale, 2),
    }


def _fallback_get_recipe_details(recipe, requested_servings=None):
    base_servings = recipe.get("servings", 1)
    target_servings = requested_servings if requested_servings is not None else base_servings
    details = {
        "recipe_id": recipe.get("recipe_id"),
        "title": recipe["title"],
        "ingredients": recipe["ingredients"],
        "instructions": recipe["instructions"],
        "prep_time_minutes": recipe.get("prep_time_minutes"),
        "servings": target_servings,
        "nutrition": None,
    }
    if recipe.get("nutrition") is not None:
        details["nutrition"] = _fallback_calculate_nutrition(
            recipe["nutrition"], base_servings, target_servings
        )
    return details


def _fallback_generate_recipes(
    ingredients,
    diet_type=None,
    allergies=None,
    macro_goals=None,
    servings=1,
    ai_provider=None,
    timeout_seconds=15,
):
    clean_ings = [str(x).strip() for x in (ingredients or []) if str(x).strip()]
    if not clean_ings:
        return {
            "ok": False,
            "error_type": "invalid_input",
            "message": "At least one confirmed ingredient is required",
            "recipes": [],
        }

    payload = {
        "ingredients": clean_ings,
        "diet_type": diet_type,
        "allergies": allergies or [],
        "macro_goals": macro_goals or {},
        "servings": servings,
    }
    raw = ai_provider(payload, timeout=timeout_seconds)
    recipes_out = []
    for rec in raw.get("recipes", []):
        base_serv = rec.get("servings", 1)
        nut = _fallback_calculate_nutrition(rec.get("nutrition") or {}, base_serv, servings)
        item = dict(rec)
        item["servings"] = servings
        item["nutrition"] = nut
        recipes_out.append(item)

    return {
        "ok": True,
        "error_type": None,
        "message": "Recipes generated successfully",
        "recipes": recipes_out,
    }


def _fallback_match_recipes(candidates, allergies=(), diet_type=None, targets=None, **kwargs):
    kept = []
    for rec in candidates or []:
        if not isinstance(rec, dict):
            continue
        item = dict(rec)
        item["goal_score"] = None
        item["goal_match"] = None
        item["allergy_warning"] = []
        kept.append(item)
    return {"recipes": kept, "excluded": []}


run_generate_recipes = _external_generate_recipes if _HAS_BACKEND_RECIPE_MODULES else _fallback_generate_recipes
run_get_recipe_details = _external_get_recipe_details if _HAS_BACKEND_RECIPE_MODULES else _fallback_get_recipe_details
run_match_recipes = _external_match_recipes if _HAS_GOAL_MATCHING else _fallback_match_recipes


EXTRA_SWAP_CANDIDATES = {
    "bulgur": [
        {
            "name": "quinoa",
            "category": "grain",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": [],
            "nutrition_delta": {"calories": 5, "protein_g": 2.0, "carbohydrates_g": -2.0, "fat_g": 0.5},
        },
        {
            "name": "cauliflower rice",
            "category": "vegetable",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": [],
            "nutrition_delta": {"calories": -85, "protein_g": -2.0, "carbohydrates_g": -18.0, "fat_g": -0.2},
        },
    ],
    "greek yogurt": [
        {
            "name": "coconut yogurt",
            "category": "plant_yogurt",
            "diet_tags": ["balanced", "vegetarian", "vegan"],
            "allergens": [],
            "nutrition_delta": {"calories": 10, "protein_g": -8.0, "carbohydrates_g": 2.0, "fat_g": 4.0},
        },
        {
            "name": "silken tofu",
            "category": "legume",
            "diet_tags": ["balanced", "low_carb", "vegetarian", "vegan", "keto"],
            "allergens": ["soy"],
            "nutrition_delta": {"calories": -25, "protein_g": -2.0, "carbohydrates_g": -2.0, "fat_g": -1.0},
        },
    ],
}


def find_safe_swaps_local(ingredient_name: str, diet_type: str | None, allergies: list[str]):
    norm_ing = normalize(ingredient_name)
    if not norm_ing:
        return []

    candidates = []
    if norm_ing in SWAP_CATALOG:
        candidates.extend(SWAP_CATALOG[norm_ing])
    if norm_ing in EXTRA_SWAP_CANDIDATES:
        candidates.extend(EXTRA_SWAP_CANDIDATES[norm_ing])

    safe_swaps = []
    for cand in candidates:
        name = normalize(cand["name"])
        cat = cand.get("category")
        tags = cand.get("allergens", [])
        diet_tags = cand.get("diet_tags", [])
        if matches_allergy(name, allergies, cat, tags):
            continue
        if not diet_ok(diet_type, diet_tags, name):
            continue
        safe_swaps.append({
            "to_ingredient": name,
            "category": cat,
            "nutrition_delta": cand.get("nutrition_delta", {}),
            "source": "catalog",
        })
    return safe_swaps


INGREDIENT_PROMPTS = {
    "tomato": "a photo of a fresh red tomato",
    "green bell pepper": "a photo of a fresh green bell pepper",
    "bell pepper": "a photo of a bell pepper",
    "chicken breast": "a photo of raw chicken breast meat",
    "chicken": "a photo of raw chicken",
    "lettuce": "a photo of fresh green lettuce leaves",
    "cucumber": "a photo of a fresh cucumber",
    "onion": "a photo of an onion",
    "garlic": "a photo of garlic cloves",
    "eggs": "a photo of eggs",
    "rice": "a photo of uncooked white rice",
    "bulgur": "a bowl of dry bulgur wheat",
    "lentils": "a bowl of lentils",
    "broccoli": "a photo of fresh green broccoli",
    "avocado": "a photo of a fresh avocado",
    "carrot": "a photo of fresh carrots",
    "potato": "a photo of potatoes",
    "spinach": "a photo of fresh spinach leaves",
    "salmon": "a photo of raw salmon fillet",
    "olive oil": "a bottle of olive oil",
    "greek yogurt": "a bowl or cup of greek yogurt",
    "oats": "a bowl of rolled oats",
    "banana": "a photo of a ripe yellow banana",
    "apple": "a photo of a fresh apple",
    "orange": "a photo of a fresh orange",
    "lemon": "a photo of a fresh yellow lemon",
    "strawberry": "a photo of fresh red strawberries",
    "mushroom": "a photo of fresh mushrooms",
}

RECIPE_TEMPLATES = [
    {
        "recipe_id": 1,
        "title": "Herb-Grilled Chicken with Rice & Roasted Tomato",
        "ingredients": ["chicken", "rice", "tomato", "garlic", "olive oil"],
        "base_nutrition": {"calories": 480, "protein_g": 46, "carbohydrates_g": 52, "fat_g": 9},
        "servings": 1,
        "prep_time_minutes": 25,
        "instructions": [
            "Season chicken with olive oil and garlic.",
            "Grill until cooked through.",
            "Serve with cooked rice and roasted tomato.",
        ],
    },
    {
        "recipe_id": 2,
        "title": "Stuffed Green Bell Pepper & Bulgur Skillet",
        "ingredients": ["green bell pepper", "bell pepper", "tomato", "onion", "olive oil"],
        "base_nutrition": {"calories": 390, "protein_g": 14, "carbohydrates_g": 58, "fat_g": 11},
        "servings": 1,
        "prep_time_minutes": 30,
        "instructions": [
            "Sauté chopped onion and green bell pepper with olive oil.",
            "Add diced tomato and simmer until tender.",
            "Serve warm and season to taste.",
        ],
    },
    {
        "recipe_id": 3,
        "title": "High-Protein Egg, Spinach & Avocado Bowl",
        "ingredients": ["eggs", "spinach", "avocado", "tomato", "olive oil"],
        "base_nutrition": {"calories": 420, "protein_g": 24, "carbohydrates_g": 12, "fat_g": 30},
        "servings": 1,
        "prep_time_minutes": 15,
        "instructions": [
            "Wilt spinach and tomato lightly in olive oil.",
            "Scramble eggs until set.",
            "Top with sliced avocado before serving.",
        ],
    },
    {
        "recipe_id": 4,
        "title": "Baked Salmon with Broccoli & Lemon",
        "ingredients": ["salmon", "broccoli", "lemon", "garlic", "olive oil"],
        "base_nutrition": {"calories": 460, "protein_g": 42, "carbohydrates_g": 14, "fat_g": 25},
        "servings": 1,
        "prep_time_minutes": 22,
        "instructions": [
            "Coat salmon and broccoli florets with olive oil, garlic, and lemon.",
            "Bake until salmon flakes easily and broccoli is tender-crisp.",
        ],
    },
]


def _local_recipe_provider(payload, timeout=15):
    selected = {normalize(item) for item in payload.get("ingredients", [])}
    diet_type = clean_diet_type(payload.get("diet_type"))
    allergies = [clean_allergy(a) for a in payload.get("allergies", []) if str(a).strip()]
    matched = []

    for tpl in RECIPE_TEMPLATES:
        tpl_ings = [normalize(x) for x in tpl["ingredients"]]
        if not (selected & set(tpl_ings)):
            continue
        if any(matches_allergy(ing, allergies) or violates_diet(ing, diet_type) for ing in tpl_ings):
            continue
        matched.append(
            {
                "recipe_id": tpl["recipe_id"],
                "title": tpl["title"],
                "ingredients": tpl["ingredients"],
                "instructions": tpl["instructions"],
                "servings": tpl["servings"],
                "prep_time_minutes": tpl["prep_time_minutes"],
                "nutrition": dict(tpl["base_nutrition"]),
            }
        )

    if matched:
        return {"recipes": matched}

    ing_list = payload.get("ingredients", [])
    primary = ing_list[0]
    secondary = ing_list[1] if len(ing_list) > 1 else None
    title_parts = [primary.title()]
    if secondary:
        title_parts.append(secondary.title())

    return {
        "recipes": [
            {
                "recipe_id": 100 + len(ing_list),
                "title": f"Quick {' & '.join(title_parts)} Bowl",
                "ingredients": ing_list,
                "instructions": [
                    f"Prepare {', '.join(ing_list)} cleanly.",
                    "Cook or assemble according to your preferred method.",
                    "Track portions to match your daily calorie and protein target.",
                ],
                "servings": 1,
                "prep_time_minutes": 15,
                "nutrition": {
                    "calories": 320,
                    "protein_g": 22,
                    "carbohydrates_g": 28,
                    "fat_g": 12,
                },
            }
        ]
    }


@st.cache_resource
def load_vision_classifier():
    return pipeline(
        "zero-shot-image-classification",
        model="openai/clip-vit-base-patch32",
    )


def detect_ingredients_locally(image_path: str, top_k: int = 3):
    classifier = load_vision_classifier()
    img = Image.open(image_path).convert("RGB")
    candidate_labels = list(INGREDIENT_PROMPTS.values())
    prompt_to_name = {v: k for k, v in INGREDIENT_PROMPTS.items()}

    preds = classifier(img, candidate_labels=candidate_labels)
    results = []
    for item in preds[:top_k]:
        ingredient_name = prompt_to_name[item["label"]]
        results.append((ingredient_name, float(item["score"])))
    return results


st.set_page_config(
    page_title="SnapMeal | Smart Meal & Ingredient Assistant",
    page_icon="🥗",
    layout="wide",
)

st.markdown(
    """
    <style>
    .main-header {
        font-size: 2.1rem;
        font-weight: 700;
        color: #1B4332;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        color: #52796F;
        margin-bottom: 1.5rem;
    }
    .ingredient-pill {
        display: inline-block;
        background-color: #D8F3DC;
        color: #1B4332;
        padding: 6px 14px;
        border-radius: 20px;
        margin: 4px;
        font-weight: 600;
    }
    </style>
    """,
    unsafe_allow_html=True,
)
api_url = os.environ.get("SNAPMEAL_API_URL", "http://127.0.0.1:8004").rstrip("/")

if not st.session_state.get("access_token"):
    st.title("🥗 SnapMeal")
    st.subheader("Sign in")

    with st.form("snapmeal_login", clear_on_submit=True):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")

    if submitted:
        if not email.strip() or not password:
            st.error("Enter your email and password.")
        else:
            try:
                response = requests.post(
                    f"{api_url}/auth/login",
                    json={"email": email.strip(), "password": password},
                    timeout=5,
                )
                if response.status_code == 401:
                    st.error("Invalid email or password.")
                else:
                    response.raise_for_status()
                    token = response.json().get("access_token")
                    if token:
                        st.session_state.access_token = token
                        st.rerun()
                    st.error("The API did not return a sign-in token.")
            except (requests.RequestException, ValueError):
                st.error("Could not sign in. Check that the SnapMeal API is running.")
            
    with st.expander("Create an account"):
        with st.form("snapmeal_register", clear_on_submit=True):
            new_username = st.text_input("Username", max_chars=50)
            new_email = st.text_input("Email")
            new_password = st.text_input("Password", type="password", max_chars=128)
            create_account = st.form_submit_button("Create account")

        if create_account:
            if not new_username.strip() or not new_email.strip():
                st.error("Enter a username and email.")
            elif len(new_password) < 8:
                st.error("Use at least 8 characters for your password.")
            else:
                try:
                    response = requests.post(
                        f"{api_url}/auth/register",
                        json={
                            "username": new_username.strip(),
                            "email": new_email.strip(),
                            "password": new_password,
                        },
                        timeout=5,
                    )

                    if response.ok:
                        st.success("Account created. Sign in using the form above.")
                    elif response.status_code == 409:
                        st.error("This email is already registered. Sign in above.")
                    elif response.status_code == 422:
                        st.error("Check your email, username, and password.")
                    else:
                        st.error("Could not create the account. Check the SnapMeal API.")
                except requests.RequestException:
                    st.error("Could not connect to the SnapMeal API.")

    st.stop()

if st.sidebar.button("Sign out"):
    st.session_state.clear()
    st.rerun()


if "ingredients" not in st.session_state:
    st.session_state.ingredients = []

if "favorites" not in st.session_state:
    st.session_state.favorites = []

if "generated_recipes" not in st.session_state:
    st.session_state.generated_recipes = []

if "last_detections" not in st.session_state:
    st.session_state.last_detections = []

if "input_service" not in st.session_state:
    st.session_state.input_service = IngredientInputService(
        known_ingredients=list(INGREDIENT_PROMPTS.keys()),
        confidence_threshold=0.45,
    )

service: IngredientInputService = st.session_state.input_service

with st.sidebar:
    st.header("👤 Nutrition Profile")

    try:
        profile_response = requests.get(
            f"{api_url}/auth/me",
            headers={
                "Authorization": f"Bearer {st.session_state['access_token']}"
            },
            timeout=5,
        )

        if profile_response.status_code == 401:
            st.session_state.clear()
            st.rerun()

        profile_response.raise_for_status()
        user_name = profile_response.json()["username"]
        st.caption(f"Signed in as {user_name}")

    except (requests.RequestException, ValueError, KeyError):
        st.error("Could not load your account. Try refreshing the page.")
        st.stop()

    diet_choice = st.selectbox("Diet Type", ALLOWED_DIET_TYPES, index=0)
    goal = st.selectbox(
        "Goal Focus",
        ["Cutting (Caloric Deficit)", "Maintenance", "Muscle Gain (Surplus)"],
    )
    target_kcal = st.number_input(
        "Daily Calorie Target (kcal)",
        min_value=800,
        max_value=6000,
        value=1550,
        step=50,
    )
    allergies = st.multiselect(
        "Allergies & Dietary Restrictions",
        ALLERGY_OPTIONS,
    )
    st.divider()
    st.metric("Active Ingredients", len(st.session_state.ingredients))
    st.metric("Curated Recipe Templates", len(RECIPE_TEMPLATES))

st.markdown('<div class="main-header">🥗 SnapMeal</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-header">Snap or upload your ingredients, manage your list, and get macro-aligned recipes</div>',
    unsafe_allow_html=True,
)

tab1, tab2, tab3, tab4 = st.tabs([
    "📸 Ingredient Input",
    "🍳 Recipe Recommendations",
    "🔄 Ingredient Swaps",
    "⭐ Favorites",
])

with tab1:
    col_cam, col_manual = st.columns([1.1, 1], gap="large")

    with col_cam:
        st.subheader("1. Camera or Gallery Upload")
        input_method = st.radio(
            "Select input source:",
            ["Upload Image", "Use Camera"],
            horizontal=True,
        )

        uploaded_file = None
        if input_method == "Upload Image":
            uploaded_file = st.file_uploader(
                "Upload ingredient image (JPG / PNG)",
                type=["jpg", "jpeg", "png"],
            )
        else:
            uploaded_file = st.camera_input("Take a photo of your ingredients")

        if uploaded_file is not None:
            temp_path = Path("temp_uploaded_ingredient.jpg")
            temp_path.write_bytes(uploaded_file.getbuffer())
            valid_path = service.upload_from_gallery(str(temp_path))

            if valid_path:
                st.image(uploaded_file, caption="Image ready for detection", use_container_width=True)
                if st.button("🔍 Detect Ingredients", type="primary", use_container_width=True):
                    with st.spinner("Analyzing ingredient with CLIP..."):
                        try:
                            detections = detect_ingredients_locally(valid_path, top_k=3)
                            api_fallback = False
                        except Exception as e:
                            st.error(f"Local model error: {e}")
                            detections, api_fallback = [], True

                    st.session_state.last_detections = detections
                    recognized, recog_fallback = service.recognize_from_image(
                        valid_path, detections
                    )
                    needs_fallback = api_fallback or recog_fallback

                    if recognized:
                        st.session_state.ingredients = service.add_manual_ingredients(
                            st.session_state.ingredients, recognized
                        )
                        st.success(f"Detected ingredients: {', '.join(recognized)}")
                        st.rerun()

                    if needs_fallback:
                        st.warning(
                            "Confidence was below threshold. Check Top predictions below or add manually."
                        )

                if st.session_state.last_detections:
                    st.caption(
                        "Top predictions: "
                        + ", ".join(
                            f"{name} ({score:.2f})"
                            for name, score in st.session_state.last_detections
                        )
                    )
            else:
                st.error("Unsupported image format or corrupted file.")

    with col_manual:
        st.subheader("2. Search & Manual Entry")
        search_query = st.text_input(
            "Search known ingredients:",
            placeholder="Type e.g. chicken, tomato, or pepper...",
        )
        if search_query:
            matches = service.search_ingredients(search_query)
            if matches:
                selected_match = st.selectbox("Matching ingredients:", matches)
                if st.button("➕ Add Selected"):
                    st.session_state.ingredients = service.add_manual_ingredients(
                        st.session_state.ingredients, [selected_match]
                    )
                    st.rerun()
            else:
                st.caption("No matching ingredients found.")

        manual_text = st.text_input(
            "Or enter ingredients manually (comma-separated):",
            placeholder="tomato, green bell pepper, chicken",
        )
        if st.button("Add to Ingredient List", use_container_width=True):
            items = [item.strip() for item in manual_text.split(",") if item.strip()]
            if items:
                st.session_state.ingredients = service.add_manual_ingredients(
                    st.session_state.ingredients, items
                )
                st.rerun()

    st.divider()
    st.subheader("🧺 Current Ingredient List")
    if st.session_state.ingredients:
        pills_html = "".join(
            f'<span class="ingredient-pill">{item}</span>'
            for item in st.session_state.ingredients
        )
        st.markdown(pills_html, unsafe_allow_html=True)

        col_del1, col_del2 = st.columns([2, 1])
        with col_del1:
            to_remove = st.selectbox("Select ingredient to remove:", st.session_state.ingredients)
        with col_del2:
            st.write("")
            st.write("")
            if st.button("🗑️ Remove Ingredient"):
                st.session_state.ingredients = service.remove_ingredient(
                    st.session_state.ingredients, to_remove
                )
                st.rerun()
    else:
        st.info("No ingredients added yet. Capture a photo, upload an image, or add items manually.")

with tab2:
    st.subheader("🍳 Recipe Recommendations")
    st.caption(
        f"Built-in recipe templates: {len(RECIPE_TEMPLATES)} | "
        f"Goal matching: {'Active' if _HAS_GOAL_MATCHING else 'Fallback'} | "
        f"Swaps module: {'Active' if _HAS_SWAPS_MODULE else 'Fallback'}"
    )

    servings = st.number_input("Servings", min_value=0.5, max_value=10.0, value=1.0, step=0.5)

    if not st.session_state.ingredients:
        st.warning("Add ingredients in the Ingredient Input tab first to generate recipes.")
    else:
        if st.button("✨ Generate Recipes", type="primary"):
            result = run_generate_recipes(
                ingredients=st.session_state.ingredients,
                diet_type=diet_choice,
                allergies=allergies,
                macro_goals={"calories": target_kcal},
                servings=servings,
                ai_provider=_local_recipe_provider,
            )
            if result["ok"]:
                detailed = [
                    run_get_recipe_details(rec, requested_servings=servings)
                    for rec in result["recipes"]
                ]
                matched_res = run_match_recipes(
                    detailed,
                    allergies=allergies,
                    diet_type=diet_choice,
                    targets={"daily_calorie_goal": target_kcal},
                )
                st.session_state.generated_recipes = matched_res.get("recipes", detailed)
            else:
                st.error(result["message"])

        for idx, rec in enumerate(st.session_state.generated_recipes):
            with st.container(border=True):
                st.markdown(f"### {rec['title']}")
                if rec.get("goal_score") is not None:
                    st.caption(f"Goal Match Score: {rec['goal_score']}/100")
                nut = rec.get("nutrition") or {}
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Calories", f"{nut.get('calories', 0)} kcal")
                m2.metric("Protein", f"{nut.get('protein_g', 0)} g")
                m3.metric("Carbs", f"{nut.get('carbohydrates_g', 0)} g")
                m4.metric("Fat", f"{nut.get('fat_g', 0)} g")
                st.write("**Ingredients:**", ", ".join(rec["ingredients"]))
                steps = rec["instructions"] if isinstance(rec["instructions"], list) else [rec["instructions"]]
                st.write("**Preparation Steps:**", " ".join(f"{i+1}. {s}" for i, s in enumerate(steps)))
                if st.button("⭐ Save to Favorites", key=f"fav_{idx}_{rec['title']}"):
                    recipe_entry = f"{rec['title']} ({nut.get('calories', 0)} kcal)"
                    if recipe_entry not in st.session_state.favorites:
                        st.session_state.favorites.append(recipe_entry)
                        st.toast("Saved to Favorites!")

with tab3:
    st.subheader("🔄 Ingredient Swaps")
    missing_item = st.text_input(
        "Enter an ingredient you want to substitute:",
        placeholder="e.g. milk, cheese, rice, egg, bulgur, or greek yogurt",
    )
    if st.button("Suggest Substitutes") and missing_item:
        swaps = find_safe_swaps_local(missing_item, diet_choice, allergies)
        if swaps:
            for sw in swaps:
                delta_str = ""
                if sw.get("nutrition_delta"):
                    d = sw["nutrition_delta"]
                    delta_str = (
                        f" | Δ kcal: {d.get('calories', 0):+g}, "
                        f"Δ P: {d.get('protein_g', 0):+g}g, "
                        f"Δ C: {d.get('carbohydrates_g', 0):+g}g, "
                        f"Δ F: {d.get('fat_g', 0):+g}g"
                    )
                st.success(f"**{sw['to_ingredient'].title()}** ({sw.get('category') or 'substitute'}){delta_str}")
        else:
            restrictions_text = ", ".join(allergies) if allergies else "None"
            st.warning(
                f"No safe catalog substitutes found for **{missing_item}** "
                f"with diet **{diet_choice}** and allergies **{restrictions_text}**."
            )

with tab4:
    st.subheader("⭐ Saved Favorites")
    if st.session_state.favorites:
        for fav in st.session_state.favorites:
            st.write(f"- {fav}")
    else:
        st.caption("No favorite recipes saved yet.")