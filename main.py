from fastapi import FastAPI
from auth import router
from user_profile import router as profile_router
from ai_nutrition import router as ai_nutrition_router

app = FastAPI(title="SnapMeal API")

app.include_router(router)
app.include_router(profile_router)
app.include_router(ai_nutrition_router)

@app.get("/")
def home():
    return {"message": "SnapMeal API is running"}