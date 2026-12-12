import os
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security = HTTPBearer()
SECRET = os.environ["JWT_SECRET"]

def create_token(user):
    return jwt.encode({
        "sub": str(user["user_id"]),
        "role": user["role"],
        "exp": datetime.now(timezone.utc) + timedelta(hours=2)
    }, SECRET, algorithm="HS256")

def current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    try:
        return jwt.decode(
            credentials.credentials,
            SECRET,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "role"]}
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token")

def admin_user(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admin access required")
    return user
