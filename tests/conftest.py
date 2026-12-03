import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ["SECRET_KEY"] = "teste-secret-key-com-tamanho-suficiente-123456"
os.environ["ADMIN_PASSWORD"] = "senha-de-teste-1"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import database
from app.db.models import Base

database_url = os.environ["DATABASE_URL"]
engine_options = {}
if database_url.startswith("sqlite"):
    engine_options = {
        "connect_args": {"check_same_thread": False},
        "poolclass": StaticPool,
    }
database.engine = create_engine(database_url, **engine_options)
database.SessionLocal = sessionmaker(
    bind=database.engine,
    autoflush=False,
    expire_on_commit=False,
)
if database.engine.dialect.name == "sqlite":
    Base.metadata.create_all(database.engine)

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def auth(client):
    r = client.post("/auth/login", json={"email": "admin@lucia.com", "password": "senha-de-teste-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
