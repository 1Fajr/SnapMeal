import os
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field
from pwdlib import PasswordHash
from psycopg.errors import UniqueViolation
from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from database.data_access import get_user_by_id
from database.data_access import (
    get_connection,
    create_user,
    get_user_by_email
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
password_hash = PasswordHash.recommended()


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


@router.post("/register", status_code=201)
def register(data: RegisterRequest):
    hashed_password = password_hash.hash(data.password)

    try:
        with get_connection() as conn:
            user_id = create_user(
                conn,
                data.username,
                data.email.lower(),
                hashed_password
            )
    except UniqueViolation:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    return {
        "message": "Account created successfully",
        "user_id": user_id
    }
class LoginRequest(BaseModel):
    email: EmailStr
    password: str

def create_access_token(user_id):
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(hours=1)
    }

    return jwt.encode(
        payload,
        os.environ["JWT_SECRET_KEY"],
        algorithm="HS256"
    )

@router.post("/login")
def login(data: LoginRequest):
    with get_connection() as conn:
        user = get_user_by_email(conn, data.email.lower())

    if not user or not password_hash.verify(
        data.password, user["password_hash"]
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    return {
    "message": "Login successful",
    "user_id": user["user_id"],
    "access_token": create_access_token(user["user_id"]),
    "token_type": "bearer"
}
security = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    try:
        payload = jwt.decode(
            credentials.credentials,
            os.environ["JWT_SECRET_KEY"],
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]}
        )
        user_id = int(payload["sub"])

    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    with get_connection() as conn:
        user = get_user_by_id(conn, user_id)

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return user


@router.get("/me")
def me(user=Depends(get_current_user)):
    return {
        "user_id": user["user_id"],
        "username": user["username"],
        "email": user["email"]
    }