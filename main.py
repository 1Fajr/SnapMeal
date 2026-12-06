from fastapi import FastAPI
from auth import router

app = FastAPI(title="SnapMeal API")

app.include_router(router)

@app.get("/")
def home():
    return {"message": "SnapMeal API is running"}