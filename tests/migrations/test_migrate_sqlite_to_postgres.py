import datetime as dt
import sqlite3

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db import database
from app.db.models import Attendant, Base, Department, Protocol, User
from app.migrations import migrate_sqlite_to_postgres as migrator


def test_migrate_importa_ids_datas_e_impede_repeticao(tmp_path, monkeypatch):
    source = tmp_path / "lucia.db"
    with sqlite3.connect(source) as sqlite_db:
        sqlite_db.execute(
            "CREATE TABLE usuarios (id INTEGER, nome TEXT, email TEXT, senha_hash TEXT, "
            "papel TEXT, ativo BOOLEAN, criado_em TEXT)"
        )
        sqlite_db.execute(
            "INSERT INTO usuarios VALUES (7, 'Admin', 'admin@example.com', 'hash', "
            "'admin', 1, '2026-01-02 12:30:00')"
        )
        sqlite_db.execute(
            "CREATE TABLE protocolos (id INTEGER, numero TEXT, departamento_chave TEXT, "
            "nome_solicitante TEXT, contato TEXT, descricao TEXT, status TEXT, "
            "criado_em TEXT, atualizado_em TEXT)"
        )
        sqlite_db.execute(
            "INSERT INTO protocolos VALUES (42, '20260102-0042', 'rh', 'Ana', '', "
            "'Teste', 'Aberto', '2026-01-02 12:30:00', '2026-01-02 12:30:00')"
        )

    engine = create_engine("sqlite://")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(
        database,
        "SessionLocal",
        sessionmaker(bind=engine, autoflush=False, expire_on_commit=False),
    )

    migrator.migrate(source)

    with database.SessionLocal() as db:
        assert db.get(User, 7).email == "admin@example.com"
        protocolo = db.get(Protocol, 42)
        assert protocolo.criado_em == dt.datetime(2026, 1, 2, 12, 30)
        assert db.scalar(select(Department.id).limit(1)) is None
        assert db.scalar(select(Attendant.id).limit(1)) is None
    with pytest.raises(RuntimeError, match="não está vazio"):
        migrator.migrate(source)
