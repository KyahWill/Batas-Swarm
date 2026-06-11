from functools import lru_cache

from agents.catalog import Catalog, seeded_catalog
from config import get_settings
from llm import QwenClient
from sessions import SessionStore


@lru_cache
def get_llm() -> QwenClient:
    return QwenClient(get_settings())


@lru_cache
def get_session_store() -> SessionStore:
    return SessionStore()


@lru_cache
def get_catalog() -> Catalog:
    return seeded_catalog()
