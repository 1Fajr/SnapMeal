from pathlib import Path
from PIL import Image
import streamlit as st
from transformers import pipeline

from database.data_access import (
    get_all_recipes,
    get_connection,
    search_recipes_by_ingredients,
)
from ingredient_input import IngredientInputService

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
    "egg": "a photo of an egg",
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
}


@st.cache_resource
def load_vision_classifier():
    return pipeline("zero-shot-image-classification", model="openai/clip-vit-base-patch32")


def detect_ingredients_locally(image_path: str, top_k: int = 3):
    classifier = load_vision_classifier()
    img = Image.open(image_path).convert("RGB")
    labels = list(INGREDIENT_PROMPTS.values())
    rev_map = {v: k for k, v in INGREDIENT_PROMPTS.items()}
    preds = classifier(img, candidate_labels=labels)
    return [(rev_map[p["label"]], float(p["score"])) for p in preds[:top_k]]


def _scale_recipe_for_display(rec: dict, requested_servings: float) -> dict:
    base_servings = float(rec.get("servings") or 1.0)
    factor = float(requested_servings) / base_servings
    ing_names = [
        i["name"] if isinstance(i, dict) else str(i)
        for i in rec.get("ingredients", [])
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


st.set_page_config(page_title="SnapMeal", page_icon="🥗", layout="wide")

st.session_state.setdefault("ingredients", [])
st.session_state.setdefault("favorites", [])
st.session_state.setdefault("generated_recipes", [])
st.session_state.setdefault("last_detections", [])
st.session_state.setdefault(
    "input_service",
    IngredientInputService(
        known_ingredients=list(INGREDIENT_PROMPTS.keys()),
        confidence_threshold=0.45,
    ),
)

service: IngredientInputService = st.session_state.input_service

with get_connection() as conn:
    db_recipe_count = len(get_all_recipes(conn))

with st.sidebar:
    st.header("👤 Nutrition Profile")
    user_name = st.text_input("Name", value="Fatimah")
    goal = st.selectbox("Goal", ["Cutting (Caloric Deficit)", "Maintenance", "Muscle Gain (Surplus)"])
    target_kcal = st.number_input("Daily Calorie Target (kcal)", min_value=800, max_value=6000, value=1550, step=50)
    allergies = st.multiselect(
        "Allergies",
        ["milk", "eggs", "gluten", "tree nuts", "peanuts", "fish", "shellfish", "soy", "sesame"],
    )
    st.divider()
    st.metric("Active Ingredients", len(st.session_state.ingredients))
    st.metric("Recipes in DB", db_recipe_count)

st.title("🥗 SnapMeal")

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
        source = st.radio("Source", ["Upload Image", "Use Camera"], horizontal=True)
        uploaded = (
            st.file_uploader("Upload JPG/PNG", type=["jpg", "jpeg", "png"])
            if source == "Upload Image"
            else st.camera_input("Take a photo")
        )
        if uploaded is not None:
            tmp = Path("temp_uploaded_ingredient.jpg")
            tmp.write_bytes(uploaded.getbuffer())
            valid = service.upload_from_gallery(str(tmp))
            if valid:
                st.image(uploaded, use_container_width=True)
                if st.button("🔍 Detect Ingredients", type="primary", use_container_width=True):
                    with st.spinner("Analyzing with CLIP..."):
                        try:
                            dets = detect_ingredients_locally(valid, top_k=3)
                            err_fb = False
                        except Exception as e:
                            st.error(f"Model error: {e}")
                            dets, err_fb = [], True
                    st.session_state.last_detections = dets
                    recog, low_conf = service.recognize_from_image(valid, dets)
                    if recog:
                        st.session_state.ingredients = service.add_manual_ingredients(st.session_state.ingredients, recog)
                        st.success(f"Detected: {', '.join(recog)}")
                        st.rerun()
                    if err_fb or low_conf:
                        st.warning("Low confidence—check predictions below or add manually.")
                if st.session_state.last_detections:
                    st.caption("Top predictions: " + ", ".join(f"{n} ({s:.2f})" for n, s in st.session_state.last_detections))
            else:
                st.error("Unsupported or corrupted image.")

    with col_manual:
        st.subheader("2. Search & Manual Entry")
        q = st.text_input("Search known ingredients:", placeholder="e.g. chicken, tomato, apple")
        if q:
            matches = service.search_ingredients(q)
            if matches:
                pick = st.selectbox("Matches:", matches)
                if st.button("➕ Add Selected"):
                    st.session_state.ingredients = service.add_manual_ingredients(st.session_state.ingredients, [pick])
                    st.rerun()
            else:
                st.caption("No matches.")

        manual_txt = st.text_input("Comma-separated ingredients:", placeholder="tomato, green bell pepper, bulgur")
        if st.button("Add to Ingredient List", use_container_width=True):
            items = [x.strip() for x in manual_txt.split(",") if x.strip()]
            if items:
                st.session_state.ingredients = service.add_manual_ingredients(st.session_state.ingredients, items)
                st.rerun()

    st.divider()
    st.subheader("🧺 Current Ingredient List")
    if st.session_state.ingredients:
        st.write(", ".join(f"`{x}`" for x in st.session_state.ingredients))
        c1, c2 = st.columns([2, 1])
        with c1:
            rem = st.selectbox("Remove ingredient:", st.session_state.ingredients)
        with c2:
            st.write("")
            st.write("")
            if st.button("🗑️ Remove Ingredient"):
                st.session_state.ingredients = service.remove_ingredient(st.session_state.ingredients, rem)
                st.rerun()
    else:
        st.info("No ingredients added yet.")

with tab2:
    st.subheader("🍳 Recipe Recommendations")
    servings = st.number_input("Servings", min_value=0.5, max_value=10.0, value=1.0, step=0.5)

    if not st.session_state.ingredients:
        st.warning("Add ingredients first.")
    else:
        if st.button("✨ Generate Recipes", type="primary"):
            with get_connection() as conn:
                found = search_recipes_by_ingredients(conn, st.session_state.ingredients)

            filtered = []
            for r in found:
                ing_lower = {i["name"].lower() for i in r.get("ingredients", [])}
                if any(a.lower() in ing_lower for a in allergies):
                    continue
                filtered.append(_scale_recipe_for_display(r, servings))

            st.session_state.generated_recipes = filtered
            if not filtered:
                st.warning("No matching recipes in DB for these ingredients/allergies.")

        for idx, rec in enumerate(st.session_state.generated_recipes):
            with st.container(border=True):
                st.markdown(f"### {rec['title']}")
                if rec.get("prep_time_minutes"):
                    st.caption(f"Prep: {rec['prep_time_minutes']} min | Servings: {rec['servings']}")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Calories", f"{rec['calories']} kcal")
                m2.metric("Protein", f"{rec['protein_g']} g")
                m3.metric("Carbs", f"{rec['carbohydrates_g']} g")
                m4.metric("Fat", f"{rec['fat_g']} g")
                st.write("**Ingredients:**", ", ".join(rec["ingredients"]))
                st.write("**Instructions:**", rec["instructions"])
                if st.button("⭐ Save to Favorites", key=f"fav_{idx}_{rec['title']}"):
                    entry = f"{rec['title']} ({rec['calories']} kcal)"
                    if entry not in st.session_state.favorites:
                        st.session_state.favorites.append(entry)
                        st.toast("Saved to Favorites!")

with tab3:
    st.subheader("🔄 Ingredient Swaps")
    sub = st.text_input("Ingredient to substitute:", placeholder="e.g. milk, cheese, rice, egg")
    if st.button("Suggest Substitutes") and sub:
        st.info(f"Substitutes for **{sub}** (Allergies: {', '.join(allergies) if allergies else 'None'}).")

with tab4:
    st.subheader("⭐ Saved Favorites")
    if st.session_state.favorites:
        for f in st.session_state.favorites:
            st.write(f"- {f}")
    else:
        st.caption("No favorite recipes saved yet.")