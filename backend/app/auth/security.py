import datetime
from typing import Any, Union, Optional
import bcrypt
import jwt
from app.config import settings

def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt (rounds=8 for fast verification on low-CPU hosts)."""
    pw_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt(rounds=8)
    return bcrypt.hashpw(pw_bytes, salt).decode('utf-8')

def needs_password_rehash(hashed_password: str) -> bool:
    """Returns True if an existing bcrypt hash uses a slow cost factor (> 8 rounds)."""
    if not hashed_password or hashed_password == "supabase_auth_managed":
        return False
    return not (hashed_password.startswith("$2b$08$") or hashed_password.startswith("$2a$08$"))

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    try:
        pw_bytes = plain_password.encode('utf-8')
        hash_bytes = hashed_password.encode('utf-8')
        return bcrypt.checkpw(pw_bytes, hash_bytes)
    except Exception:
        return False

def create_access_token(subject: Union[str, Any], role: str, expires_delta: Optional[datetime.timedelta] = None) -> str:
    """Generate a JWT token with subject (user id), role, and expiration."""
    now = datetime.datetime.now(datetime.timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + datetime.timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode = {
        "exp": expire,
        "sub": str(subject),
        "role": role,
        "iat": now
    }
    encoded_jwt = jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.ALGORITHM)
    return encoded_jwt

def decode_access_token(token: str) -> Optional[dict]:
    """Decode and validate a JWT access token."""
    try:
        decoded = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.ALGORITHM])
        return decoded
    except jwt.PyJWTError:
        return None
