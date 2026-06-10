from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from routers.auth import router as auth_router
from routers.chat import router as chat_router
from routers.index import router as index_router
from routers.inquiry import router as inquiry_router

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Orchestrator")

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

app.include_router(index_router)
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(inquiry_router)


@app.get("/healthz")
def healthz():
    return {"message": "healthy"}
