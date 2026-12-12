from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, Field
from pwdlib import PasswordHash
from psycopg2.errors import UniqueViolation
from common import db
from security import create_token, current_user

app = FastAPI(title="Auth Service")
password_hash = PasswordHash.recommended()

class Register(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)

class Login(BaseModel):
    email: str
    password: str

@app.get("/health")
def health():
    with db("users_db") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return {"status": "ok"}

@app.post("/api/auth/register", status_code=201)
def register(data: Register):
    email = data.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, "Invalid email")
    try:
        with db("users_db") as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO users
                    (email, name, password_hash)
                    VALUES (%s, %s, %s)
                    RETURNING user_id, email, name, role
                """, (
                    email,
                    data.name,
                    password_hash.hash(data.password)
                ))
                return cur.fetchone()
    except UniqueViolation:
        raise HTTPException(409, "Email already registered")

@app.post("/api/auth/login")
def login(data: Login):
    with db("users_db") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM users WHERE email = %s",
                (data.email.strip().lower(),)
            )
            user = cur.fetchone()

    if not user or not password_hash.verify(
        data.password, user["password_hash"]
    ):
        raise HTTPException(401, "Invalid email or password")

    return {
        "access_token": create_token(user),
        "token_type": "bearer"
    }

@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    with db("users_db") as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, email, name, role
                FROM users WHERE user_id = %s
            """, (int(user["sub"]),))
            result = cur.fetchone()
            if not result:
                raise HTTPException(404, "User not found")
            return result
