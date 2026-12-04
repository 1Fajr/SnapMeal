# SnapMeal Database & Data Access (Member 5)

## Files
- schema.sql      creates the 10 tables from SDD Section 6 (constraints + indexes)
- seed.sql        dummy test data (3 users, ingredients, recipes, history)
- data_access.py  Data Access Layer: all SQL, parameterized, used by the backend

## Setup
1. Install PostgreSQL and create the database:
   createdb snapmeal_db   # (or: psql -U postgres -c "CREATE DATABASE snapmeal_db;")
2. Create tables and load test data (add -U postgres if your setup needs it):
   psql -d snapmeal_db -f schema.sql
   psql -d snapmeal_db -f seed.sql
3. Python side:
   pip install "psycopg[binary]"
   Default connection: postgresql://localhost/snapmeal_db (your OS user; works with Homebrew on Mac).
   Other setups: set DATABASE_URL=postgresql://USER:PASSWORD@localhost:5432/snapmeal_db
4. Check everything works:  python test_data_access.py

## Use from the backend (FastAPI)
    from data_access import get_connection, get_user_by_email
    with get_connection() as conn:
        user = get_user_by_email(conn, "user1@example.com")

Seed password hashes are placeholders. The backend (Auth module) must store real hashes (e.g., bcrypt).
