"""
User Profile Module (SDD 5.1) - Member 2.

Lets a logged-in user view and update:
  - username (display name)
  - diet_type
  - daily targets: calories, protein, carbohydrates, fat
  - allergies (stored in USER_ALLERGIES)

Every endpoint requires a valid session token (Auth & Session, auth.get_current_user),
and a user can only read or change their own profile.

Endpoints (registered in main.py):
  GET    /profile                  view own profile
  PUT    /profile                  update name, diet type, targets and allergy list
  POST   /profile/allergies        add one allergy
  DELETE /profile/allergies/{name} remove one allergy
  GET    /profile/options          allowed diet types and allergy checklist (for the app screen)
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from auth import get_current_user
from database.data_access import (
    add_allergy,
    get_allergies,
    get_connection,
    get_user_by_id,
    remove_allergy,
    update_user_profile,
    update_username,
)

router = APIRouter(prefix="/profile", tags=["User Profile"])

# Diet types the app offers. They match the diet rules in ingredient_swaps.py,
# so Goal Matching and Ingredient Swaps understand every value saved here.
ALLOWED_DIET_TYPES = ["balanced", "vegetarian", "vegan", "halal", "keto", "low_carb"]

# Allergy checklist shown in the app. Each item has keyword rules in ingredient_swaps.py.
ALLERGY_OPTIONS = ["peanuts", "tree nuts", "milk", "eggs", "gluten",
                   "shellfish", "fish", "soy", "sesame"]

# Accepted ranges for daily targets (protects against typos such as 20000 kcal).
CALORIE_RANGE = (800, 6000)
PROTEIN_RANGE = (0, 400)
CARBS_RANGE = (0, 800)
FAT_RANGE = (0, 300)


# ---------------------------------------------------------------------------
# Validation helpers (no database)
# ---------------------------------------------------------------------------
def clean_allergy(name: str) -> str:
    """Lowercase, trim and collapse spaces, e.g. '  Tree  Nuts ' -> 'tree nuts'."""
    cleaned = " ".join(str(name).strip().lower().split())
    if not cleaned:
        raise ValueError("Allergy name cannot be empty")
    if len(cleaned) > 100:
        raise ValueError("Allergy name must be at most 100 characters")
    return cleaned


def clean_diet_type(value: Optional[str]) -> Optional[str]:
    """Normalize the diet type and check it is one of the allowed values."""
    if value is None or not str(value).strip():
        return None
    diet = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if diet not in ALLOWED_DIET_TYPES:
        raise ValueError(f"diet_type must be one of: {', '.join(ALLOWED_DIET_TYPES)}")
    return diet


class ProfileUpdate(BaseModel):
    """Body of PUT /profile. All fields are required so the saved profile is always complete."""
    username: str = Field(min_length=1, max_length=50)
    diet_type: Optional[str] = None
    daily_calorie_goal: float = Field(ge=CALORIE_RANGE[0], le=CALORIE_RANGE[1])
    daily_protein_goal: float = Field(ge=PROTEIN_RANGE[0], le=PROTEIN_RANGE[1])
    daily_carbs_goal: float = Field(ge=CARBS_RANGE[0], le=CARBS_RANGE[1])
    daily_fat_goal: float = Field(ge=FAT_RANGE[0], le=FAT_RANGE[1])
    allergies: List[str] = Field(default_factory=list, max_length=30)

    @field_validator("username")
    @classmethod
    def username_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Full name is required")
        return value

    @field_validator("diet_type")
    @classmethod
    def check_diet_type(cls, value):
        return clean_diet_type(value)

    @field_validator("allergies")
    @classmethod
    def check_allergies(cls, values: List[str]) -> List[str]:
        # Clean every name and drop duplicates while keeping the order.
        return list(dict.fromkeys(clean_allergy(v) for v in values))


class AllergyRequest(BaseModel):
    """Body of POST /profile/allergies."""
    allergy_name: str

    @field_validator("allergy_name")
    @classmethod
    def check_name(cls, value: str) -> str:
        return clean_allergy(value)


# ---------------------------------------------------------------------------
# Service functions (use the Data Access Layer; no SQL here)
# ---------------------------------------------------------------------------
def build_profile(conn, user_id: int) -> dict:
    """Return the profile in the format the app displays."""
    user = get_user_by_id(conn, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "user_id": user["user_id"],
        "username": user["username"],
        "email": user["email"],
        "diet_type": user["diet_type"],
        "daily_calorie_goal": _number(user["daily_calorie_goal"]),
        "daily_protein_goal": _number(user["daily_protein_goal"]),
        "daily_carbs_goal": _number(user["daily_carbs_goal"]),
        "daily_fat_goal": _number(user["daily_fat_goal"]),
        "allergies": sorted(get_allergies(conn, user_id)),
    }


def save_profile(conn, user_id: int, data: ProfileUpdate) -> dict:
    """Save name, diet, targets and the full allergy list in one transaction."""
    update_username(conn, user_id, data.username)
    update_user_profile(conn, user_id, data.diet_type, data.daily_calorie_goal,
                        data.daily_protein_goal, data.daily_carbs_goal, data.daily_fat_goal)

    current = set(get_allergies(conn, user_id))
    wanted = set(data.allergies)
    for name in current - wanted:
        remove_allergy(conn, user_id, name)
    for name in wanted - current:
        add_allergy(conn, user_id, name)

    return build_profile(conn, user_id)


def _number(value):
    """NUMERIC columns come back as Decimal; JSON needs a plain number."""
    return None if value is None else float(value)


# ---------------------------------------------------------------------------
# REST endpoints
# ---------------------------------------------------------------------------
@router.get("/options")
def profile_options():
    return {"diet_types": ALLOWED_DIET_TYPES, "allergies": ALLERGY_OPTIONS}


@router.get("")
def view_profile(user=Depends(get_current_user)):
    with get_connection() as conn:
        return build_profile(conn, user["user_id"])


@router.put("")
def update_profile(data: ProfileUpdate, user=Depends(get_current_user)):
    # Invalid input (empty name, unknown diet type, out-of-range targets) is rejected by
    # FastAPI with status 422 before this code runs, so nothing invalid is saved.
    with get_connection() as conn:
        profile = save_profile(conn, user["user_id"], data)
    return {"message": "Profile saved successfully", "profile": profile}


@router.post("/allergies", status_code=201)
def add_user_allergy(data: AllergyRequest, user=Depends(get_current_user)):
    with get_connection() as conn:
        add_allergy(conn, user["user_id"], data.allergy_name)
        allergies = sorted(get_allergies(conn, user["user_id"]))
    return {"message": f"Allergy '{data.allergy_name}' added", "allergies": allergies}


@router.delete("/allergies/{allergy_name}")
def remove_user_allergy(allergy_name: str, user=Depends(get_current_user)):
    try:
        name = clean_allergy(allergy_name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    with get_connection() as conn:
        if name not in get_allergies(conn, user["user_id"]):
            raise HTTPException(status_code=404, detail=f"Allergy '{name}' is not in your profile")
        remove_allergy(conn, user["user_id"], name)
        allergies = sorted(get_allergies(conn, user["user_id"]))
    return {"message": f"Allergy '{name}' removed", "allergies": allergies}
