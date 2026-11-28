import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_token, hash_password
from app.database import Base, Usuario, get_db
from app.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with test_session() as db:
        db.add_all([
            Usuario(
                nome="Administrador",
                email="admin@example.com",
                senha_hash=hash_password("senha-admin"),
                papel="admin",
                ativo=True,
            ),
            Usuario(
                nome="Atendente",
                email="atendente@example.com",
                senha_hash=hash_password("senha-atendente"),
                papel="atendente",
                ativo=True,
            ),
        ])
        db.commit()

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def authorization(email, papel):
    token = create_token({"sub": email, "papel": papel})
    return {"Authorization": f"Bearer {token}"}


def test_usuarios_requerem_autenticacao(client):
    response = client.get("/usuarios")

    assert response.status_code == 401


def test_apenas_admin_pode_listar_usuarios(client):
    atendente = authorization("atendente@example.com", "atendente")
    admin = authorization("admin@example.com", "admin")

    assert client.get("/usuarios", headers=atendente).status_code == 403
    response = client.get("/usuarios", headers=admin)

    assert response.status_code == 200
    assert {user["papel"] for user in response.json()} == {"admin", "atendente"}


def test_apenas_admin_pode_criar_usuarios(client):
    body = {
        "nome": "Novo atendente",
        "email": "novo@example.com",
        "senha": "senha-nova",
        "papel": "atendente",
    }

    denied = client.post(
        "/usuarios",
        headers=authorization("atendente@example.com", "atendente"),
        json=body,
    )
    allowed = client.post(
        "/usuarios",
        headers=authorization("admin@example.com", "admin"),
        json=body,
    )

    assert denied.status_code == 403
    assert allowed.status_code == 201
    assert allowed.json()["email"] == "novo@example.com"
