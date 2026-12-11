from fastapi import FastAPI

from ai_nutrition import router as ai_nutrition_router
from auth import router as auth_router
from recipe_routes import router as recipe_router
from user_profile import router as profile_router
from pathlib import Path
from fastapi.responses import FileResponse


app = FastAPI(title="SnapMeal API")

app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(ai_nutrition_router)
app.include_router(recipe_router)


@app.get("/")
def home():
    return {"message": "SnapMeal API is running"}
@app.get("/app", include_in_schema=False)
def user_interface():
    return FileResponse(Path(__file__).with_name("snapmeal_ui.html"))