import os
from pathlib import Path

from PIL import Image
import requests
import streamlit as st
from transformers import pipeline

from goal_matching import match_recipes
from ingredient_swaps import SWAP_CATALOG, suggest_swaps
from user_profile import ALLERGY_OPTIONS, ALLOWED_DIET_TYPES
from database.data_access import (
    get_all_recipes,
    get_connection,
    search_recipes_by_ingredients,
)

try:
    from ingredient_input import IngredientInputService
except ImportError:
    class IngredientInputService:
        def __init__(self, known_ingredients=None, confidence_threshold=0.65):
            self.known_ingredients = [str(x).strip().lower() for x in (known_ingredients or [])]
            self.confidence_threshold = float(confidence_threshold)

        def upload_from_gallery(self, file_path: str):
            p = Path(file_path)
            return str(p) if p.exists() and p.suffix.lower() in {".jpg", ".jpeg", ".png"} else None

        def recognize_from_image(self, image_path: str, detections):
            recognized = []
            low_conf = False
            for label, score in (detections or []):
                clean = str(label).strip().lower()
                if float(score) >= self.confidence_threshold:
                    matched = [k for k in self.known_ingredients if k in clean or clean in k]
                    recognized.extend(matched if matched else [clean])
                else:
                    low_conf = True
            return recognized, low_conf

        def send_image_to_vision_api(self, image_path: str, api_url: str):
            return [], True

        def search_ingredients(self, query: str):
            q = str(query).strip().lower()
            if not q:
                return []
            return [item for item in self.known_ingredients if q in item]

        def add_manual_ingredients(self, current_list, new_items):
            out = list(current_list or [])
            seen = {x.lower() for x in out}
            for item in (new_items or []):
                clean = str(item).strip().lower()
                if clean and clean not in seen:
                    seen.add(clean)
                    out.append(clean)
            return out

        def remove_ingredient(self, current_list, item_to_remove):
            target = str(item_to_remove).strip().lower()
            return [x for x in (current_list or []) if x.lower() != target]


@st.cache_resource
def load_vision_classifier():
    return pipeline("image-classification", model="google/vit-base-patch16-224")


def detect_ingredients_locally(image_path: str, top_k: int = 3):
    classifier = load_vision_classifier()
    img = Image.open(image_path).convert("RGB")
    preds = classifier(img, top_k=top_k)
    return [(item["label"].lower(), float(item["score"])) for item in preds]


def _scale_recipe_for_display(rec: dict, requested_servings: float) -> dict:
    base_servings = float(rec.get("servings") or 1.0)
    factor = float(requested_servings) / base_servings if base_servings else 1.0
    ing_names = [
        ing["name"] if isinstance(ing, dict) else str(ing)
        for ing in rec.get("ingredients", [])
    ]
    return {
        "recipe_id": rec.get("recipe_id"),
        "title": rec["title"],
        "servings": requested_servings,
        "prep_time_minutes": rec.get("prep_time_minutes"),
        "ingredients": ing_names,
        "instructions": rec.get("instructions", ""),
        "calories": round(float(rec.get("calories") or 0) * factor, 2),
        "protein_g": round(float(rec.get("protein_g") or 0) * factor, 2),
        "carbohydrates_g": round(float(rec.get("carbohydrates_g") or 0) * factor, 2),
        "fat_g": round(float(rec.get("fat_g") or 0) * factor, 2),
    }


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


# Initialize session state
if "ingredients" not in st.session_state:
    st.session_state.ingredients = []

if "favorites" not in st.session_state:
    st.session_state.favorites = []

if "generated_recipes" not in st.session_state:
    st.session_state.generated_recipes = []

if "input_service" not in st.session_state:
    st.session_state.input_service = IngredientInputService(
        known_ingredients=[
            "chicken breast",
            "chicken",
            "rice",
            "tomato",
            "onion",
            "garlic",
            "olive oil",
            "egg",
            "eggs",
            "oats",
            "greek yogurt",
            "milk",
            "broccoli",
            "salmon",
            "avocado",
            "lentils",
            "bulgur",
            "pasta",
            "potato",
            "carrot",
            "mushroom",
            "spinach",
            "green bell pepper",
            "bell pepper",
            "cucumber",
            "lettuce",
            "lemon",
            "orange",
            "apple",
            "banana",
            "strawberry",
            "cheese",
        ],
        confidence_threshold=0.65,
    )

service: IngredientInputService = st.session_state.input_service

with get_connection() as conn:
    db_recipe_count = len(get_all_recipes(conn))

# Sidebar: User Profile & Nutrition Goals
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
    goal = st.selectbox(
        "Goal",
        ["Cutting (Caloric Deficit)", "Maintenance", "Muscle Gain (Surplus)"],
    )
    target_kcal = st.number_input(
        "Daily Calorie Target (kcal)",
        min_value=1000,
        max_value=4500,
        value=1550,
        step=50,
    )
    c1, c2, c3 = st.columns(3)
    target_protein = c1.number_input("Protein (g)", min_value=0, max_value=400, value=120, step=5)
    target_carbs = c2.number_input("Carbs (g)", min_value=0, max_value=800, value=150, step=5)
    target_fat = c3.number_input("Fat (g)", min_value=0, max_value=300, value=50, step=5)
    diet_type = st.selectbox("Diet Type", ALLOWED_DIET_TYPES)
    # Same allergy list as the User Profile module, so Goal Matching recognises every option
    allergies = st.multiselect("Allergies", ALLERGY_OPTIONS)
    st.divider()
    st.metric("Active Ingredients", len(st.session_state.ingredients))
    st.metric("Recipes in DB", db_recipe_count)

# Main Title
st.markdown('<div class="main-header">🥗 SnapMeal</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-header">Snap or upload your ingredients, manage your list, and get macro-aligned recipes</div>',
    unsafe_allow_html=True,
)

# Navigation Tabs
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📸 Ingredient Input",
    "🍳 Recipe Recommendations",
    "🔄 Ingredient Swaps",
    "⭐ Favorites",
    "🕒 Meal History",
])

# --- Tab 1: Ingredient Input (Member 3) ---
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

        detection_mode = st.selectbox(
            "Detection mode:",
            ["Local Vision Model (Auto)", "External Vision API"],
        )
        vision_api_url = ""
        if detection_mode == "External Vision API":
            vision_api_url = st.text_input(
                "Vision API Endpoint",
                placeholder="https://your-vision-api/detect",
            )

        if uploaded_file is not None:
            temp_path = Path("temp_uploaded_ingredient.jpg")
            temp_path.write_bytes(uploaded_file.getbuffer())
            valid_path = service.upload_from_gallery(str(temp_path))

            if valid_path:
                st.image(uploaded_file, caption="Image ready for detection", use_container_width=True)
                if st.button("🔍 Detect Ingredients", type="primary", use_container_width=True):
                    if detection_mode == "Local Vision Model (Auto)":
                        with st.spinner("Analyzing image locally..."):
                            try:
                                detections = detect_ingredients_locally(valid_path, top_k=3)
                                api_fallback = False
                            except Exception:
                                detections, api_fallback = [], True
                    elif vision_api_url.strip():
                        with st.spinner("Sending image to Vision API..."):
                            detections, api_fallback = service.send_image_to_vision_api(
                                valid_path, api_url=vision_api_url.strip()
                            )
                    else:
                        detections, api_fallback = [], True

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
                            "Could not confidently identify the ingredient automatically. "
                            "Use Search or Manual Entry on the right to add or adjust it."
                        )
            else:
                st.error("Unsupported image format or corrupted file.")

    with col_manual:
        st.subheader("2. Search & Manual Entry")
        search_query = st.text_input(
            "Search known ingredients:",
            placeholder="Type e.g. chicken, tom, or pepper...",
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
            placeholder="green bell pepper, rice, garlic",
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

# --- Tab 2: Recipe Recommendations ---
with tab2:
    st.subheader("🍳 Recipe Recommendations")
    servings = st.number_input("Servings", min_value=0.5, max_value=10.0, value=1.0, step=0.5)

    if not st.session_state.ingredients:
        st.warning("Add ingredients in the Ingredient Input tab first to generate recipes.")
    else:
        if st.button("✨ Generate Recipes", type="primary"):
            with get_connection() as conn:
                matched = search_recipes_by_ingredients(conn, st.session_state.ingredients)

            # Goal Matching (SDD 5.7): remove recipes with allergens or that break the diet,
            # then rank the rest by closeness to the user's macro targets.
            candidates = []
            for rec in matched:
                candidate = dict(rec)
                candidate["nutrition"] = {
                    "calories": rec.get("calories"),
                    "protein_g": rec.get("protein_g"),
                    "carbohydrates_g": rec.get("carbohydrates_g"),
                    "fat_g": rec.get("fat_g"),
                }
                candidates.append(candidate)

            result = match_recipes(
                candidates,
                allergies=allergies,
                diet_type=diet_type,
                targets={
                    "calories": target_kcal,
                    "protein_g": target_protein,
                    "carbohydrates_g": target_carbs,
                    "fat_g": target_fat,
                },
            )

            filtered = []
            for rec in result["recipes"]:
                shown = _scale_recipe_for_display(rec, servings)
                shown["goal_score"] = rec["goal_score"]
                shown["goal_match"] = rec["goal_match"]
                filtered.append(shown)

            st.session_state.generated_recipes = filtered
            st.session_state.excluded_recipes = result["excluded"]
            if not filtered:
                st.warning("No matching recipes found in the database for these ingredients/allergies.")
            else:
                st.success(f"Found {len(filtered)} matching recipe(s) for {goal} ({target_kcal} kcal/day):")

        for item in st.session_state.get("excluded_recipes", []):
            reason = "allergy" if item["reason"] == "allergy" else "diet type"
            st.error(f"Excluded: {item['title']} ({reason}: {', '.join(item['ingredients'])})")

        for idx, rec in enumerate(st.session_state.generated_recipes):
            with st.container(border=True):
                st.markdown(f"### {rec['title']}")
                if rec.get("goal_score") is not None:
                    badge = "Goal match" if rec.get("goal_match") else "Partial match"
                    st.caption(f"{badge}: {rec['goal_score']} / 100")
                if rec.get("prep_time_minutes"):
                    st.caption(f"Prep time: {rec['prep_time_minutes']} min | Servings: {rec['servings']}")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Calories", f"{rec['calories']} kcal")
                m2.metric("Protein", f"{rec['protein_g']} g")
                m3.metric("Carbs", f"{rec['carbohydrates_g']} g")
                m4.metric("Fat", f"{rec['fat_g']} g")
                st.write("*Ingredients Used:*", ", ".join(rec["ingredients"]))
                st.write("*Preparation Steps:*", rec["instructions"])
                if st.button("⭐ Save to Favorites", key=f"fav_{idx}_{rec['title']}"):
                    recipe_entry = f"{rec['title']} ({rec['calories']} kcal)"
                    if recipe_entry not in st.session_state.favorites:
                        st.session_state.favorites.append(recipe_entry)
                        st.toast("Saved to Favorites!")

# --- Tab 3: Ingredient Swaps ---
with tab3:
    st.subheader("🔄 Ingredient Swaps")
    missing_item = st.text_input(
        "Enter an ingredient you want to substitute:",
        placeholder="e.g. greek yogurt or bulgur",
    )
    if st.button("Suggest Substitutes") and missing_item.strip():
        # Ingredient Swaps module: catalog substitutes filtered by the user's
        # allergies and diet type from the profile panel.
        swap_result = suggest_swaps(missing_item, allergies, diet_type)
        restrictions_text = ", ".join(allergies) if allergies else "None"
        st.caption(f"Allergies: {restrictions_text} | Diet type: {diet_type}")

        if swap_result["status"] == "ok":
            st.success(f"Safe substitutes for {missing_item.strip()}:")
            for swap in swap_result["swaps"]:
                with st.container(border=True):
                    st.markdown(f"**{swap['to_ingredient'].title()}** ({swap['category']})")
                    delta = swap.get("nutrition_delta") or {}
                    if delta:
                        st.caption(
                            "Change per serving: "
                            f"{delta.get('calories', 0):+g} kcal, "
                            f"{delta.get('protein_g', 0):+g} g protein, "
                            f"{delta.get('carbohydrates_g', 0):+g} g carbs, "
                            f"{delta.get('fat_g', 0):+g} g fat"
                        )
        elif swap_result["status"] == "no_safe_alternative":
            st.warning("No safe substitute was found for your allergies and diet type.")
        else:
            st.info(
                "No known substitutes for this ingredient. "
                "Available: " + ", ".join(sorted(SWAP_CATALOG))
            )

# --- Tab 4: Favorites ---
with tab4:
    st.subheader("⭐ Saved Favorites")
    if st.session_state.favorites:
        for fav in st.session_state.favorites:
            st.write(f"- {fav}")
    else:
        st.caption("No favorite recipes saved yet.")
with tab5:
    st.subheader("🕒 Meal History")

    if st.button("Load meal history", key="load_meal_history"):
        st.session_state.pop("meal_history", None)

        try:
            history_response = requests.get(
                f"{api_url}/meal-history",
                headers={
                    "Authorization": f"Bearer {st.session_state['access_token']}"
                },
                timeout=5,
            )
            history_response.raise_for_status()
            history = history_response.json()

            if not isinstance(history, list):
                raise ValueError("Expected a list of meals")

            st.session_state.meal_history = history

        except (requests.RequestException, ValueError):
            st.error("Could not load meal history. Check the API and try again.")

    if "meal_history" in st.session_state:
        if st.session_state.meal_history:
            for meal in st.session_state.meal_history:
                st.text(meal["title"])
                if meal.get("generated_at"):
                    st.caption(meal["generated_at"])
        else:
            st.info("No meals in your history yet.")