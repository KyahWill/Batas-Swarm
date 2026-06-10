from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()
STATIC_DIR = Path(__file__).resolve().parent.parent / "static/chat"


@router.get("/chat")
def chat():
    return FileResponse(STATIC_DIR / "index.html")
