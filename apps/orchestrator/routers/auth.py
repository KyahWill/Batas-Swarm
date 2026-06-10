from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()
STATIC_DIR = Path(__file__).resolve().parent.parent / "static" / "auth"


@router.get("/signin")
def signin():
    return FileResponse(STATIC_DIR / "signin.html")


@router.get("/signup")
def signup():
    return FileResponse(STATIC_DIR / "signup.html")
