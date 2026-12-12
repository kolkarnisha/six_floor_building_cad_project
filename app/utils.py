"""Small helpers: paths, URLs, password hashing, JWT, auth dependency."""
from __future__ import annotations

import re
import time

import orjson
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Optional

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from loguru import logger
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def dumps_json(obj) -> str:
    """Fast, pretty JSON (orjson) that understands numpy / datetimes."""
    return orjson.dumps(obj, option=orjson.OPT_INDENT_2 | orjson.OPT_SERIALIZE_NUMPY, default=str).decode()


# ---- paths / urls -----------------------------------------------------------
def project_output_dir(project_id: int) -> Path:
    d = settings.OUTPUT_DIR / f"project_{project_id}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def project_upload_dir(project_id: int) -> Path:
    d = settings.UPLOAD_DIR / f"project_{project_id}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def rel_to_static(path: Path) -> str:
    return path.resolve().relative_to(settings.STATIC_DIR.resolve()).as_posix()


def static_url(path: Path) -> str:
    return "/static/" + rel_to_static(path)


def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or "file"


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def timed(label: str):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            t = time.perf_counter()
            try:
                return fn(*a, **kw)
            finally:
                logger.info("{} took {:.2f}s", label, time.perf_counter() - t)
        return wrapper
    return deco


# ---- auth ---------------------------------------------------------------------------
def hash_password(pw: str) -> str:
    return pwd_context.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    return pwd_context.verify(pw, hashed)


def create_access_token(subject: str, minutes: Optional[int] = None) -> str:
    exp = datetime.utcnow() + timedelta(minutes=minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({"sub": subject, "exp": exp}, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_current_user_optional(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    """Returns the logged-in user or None (the app is usable anonymously)."""
    from .models import User
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return db.query(User).filter(User.username == payload.get("sub")).first()
