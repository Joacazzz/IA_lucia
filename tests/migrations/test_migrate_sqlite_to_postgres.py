import datetime as dt
import sqlite3

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db import database
from app.db.models import Attendant, Department, Protocol, User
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
            "INSERT INTO usuarios VALUES (8, 'Maria', 'm@x.com', 'hash', "
            "'atendente', 1, '2026-01-02 12:30:00')"
        )
        sqlite_db.execute(
            "CREATE TABLE atendentes (id INTEGER, nome TEXT, email TEXT, "
            "departamento_chave TEXT, ativo BOOLEAN)"
        )
        sqlite_db.execute(
            "INSERT INTO atendentes VALUES (3, 'Maria', 'm@x.com', 'rh', 1)"
        )
        sqlite_db.execute(
            "CREATE TABLE protocolos (id INTEGER, numero TEXT, departamento_chave TEXT, "
            "nome_solicitante TEXT, contato TEXT, descricao TEXT, status TEXT, "
            "criado_em TEXT, atualizado_em TEXT, assigned_atendente_id INTEGER, "
            "assigned_atendente_nome TEXT)"
        )
        sqlite_db.execute(
            "INSERT INTO protocolos VALUES (42, '20260102-0042', 'rh', 'Ana', '', "
            "'Teste', 'Aberto', '2026-01-02 12:30:00', '2026-01-02 12:30:00', "
            "3, 'Maria')"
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
        assert protocolo.departamento_origem_chave == "rh"
        assert protocolo.legacy_nome_solicitante == "Ana"
        assert protocolo.legacy_contato == ""
        assert protocolo.responsavel_user_id == 8
        assert protocolo.responsavel_nome == "Maria"
        assert protocolo.legacy_assigned_atendente_id == 3
        assert db.scalar(select(Department.id).limit(1)) is None
        assert db.scalar(select(Attendant.id).limit(1)) == 3
    with pytest.raises(RuntimeError, match="não está vazio"):
        migrator.migrate(source)


def test_alembic_atualiza_schema_antigo_e_preserva_dados():
    from alembic import command
    from alembic.config import Config

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TABLE usuarios (
                id INTEGER PRIMARY KEY,
                nome VARCHAR(200) NOT NULL,
                email VARCHAR(320) NOT NULL,
                senha_hash VARCHAR(255) NOT NULL,
                papel VARCHAR(40) NOT NULL,
                departamento_chave VARCHAR(40),
                ativo BOOLEAN NOT NULL,
                criado_em DATETIME NOT NULL
            )
        """)
        connection.exec_driver_sql("""
            INSERT INTO usuarios VALUES (
                7, 'Ana', 'ana@example.com', 'hash', 'atendente', 'rh', 1,
                '2026-01-02 12:00:00'
            )
        """)
        connection.exec_driver_sql("""
            CREATE TABLE protocolos (
                id INTEGER PRIMARY KEY,
                numero VARCHAR(40),
                departamento_chave VARCHAR(40) NOT NULL,
                nome_solicitante VARCHAR(200) NOT NULL,
                contato VARCHAR(200) NOT NULL,
                descricao TEXT NOT NULL,
                status VARCHAR(40) NOT NULL,
                criado_em DATETIME NOT NULL,
                atualizado_em DATETIME NOT NULL,
                assigned_atendente_id INTEGER,
                assigned_atendente_nome VARCHAR(200),
                sla_horas INTEGER,
                sla_due_at DATETIME,
                resolvido_em DATETIME,
                cancelado_em DATETIME
            )
        """)
        connection.exec_driver_sql("""
            INSERT INTO protocolos (
                id, numero, departamento_chave, nome_solicitante, contato,
                descricao, status, criado_em, atualizado_em, assigned_atendente_id,
                assigned_atendente_nome
            ) VALUES (
                42, '20260102-0042', 'rh', 'Ana', 'ana@example.com',
                'Solicitação antiga', 'Aberto', '2026-01-02 12:00:00',
                '2026-01-02 12:00:00', 3, 'Ana'
            )
        """)
        connection.exec_driver_sql("""
            CREATE TABLE atendentes (
                id INTEGER PRIMARY KEY,
                nome VARCHAR(200) NOT NULL,
                email VARCHAR(320) NOT NULL,
                departamento_chave VARCHAR(40) NOT NULL,
                ativo BOOLEAN NOT NULL
            )
        """)
        connection.exec_driver_sql("""
            INSERT INTO atendentes VALUES (
                3, 'Ana', 'ana@example.com', 'rh', 1
            )
        """)
        connection.exec_driver_sql("""
            CREATE TABLE protocolo_historico (
                id INTEGER PRIMARY KEY,
                protocol_id INTEGER NOT NULL,
                event VARCHAR(40) NOT NULL,
                actor_id INTEGER NOT NULL,
                actor_nome VARCHAR(200) NOT NULL,
                created_at DATETIME NOT NULL
            )
        """)
        connection.exec_driver_sql("""
            INSERT INTO protocolo_historico VALUES (
                1, 42, 'created', 7, 'Ana', '2026-01-02 12:00:00'
            )
        """)

    config = Config("alembic.ini")
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

    with engine.connect() as connection:
        protocolo = connection.exec_driver_sql(
            "SELECT departamento_origem_chave, criado_por_user_id, "
            "criado_por_nome, nome_solicitante, contato, responsavel_user_id, "
            "responsavel_nome "
            "FROM protocolos WHERE id = 42"
        ).one()
        assert protocolo == ("rh", 7, "Ana", "Ana", "ana@example.com", 7, "Ana")
        assert connection.exec_driver_sql(
            "SELECT workflow_state, critico, arquivado FROM protocolos WHERE id = 42"
        ).one() == ("ABERTO", 0, 0)
        assert connection.exec_driver_sql(
            "SELECT trigger_type FROM protocolo_historico WHERE id = 1"
        ).scalar_one() == "user"
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM aprovacoes"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT auth_version, sobrenome, telefone, cpf, tenant_key, foto_perfil, status_presenca, pendente_aprovacao "
            "FROM usuarios WHERE id = 7"
        ).one() == (0, None, None, None, "default", None, "disponivel", 0)
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM memorias_longo_prazo WHERE aprovada = 1"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM sessoes_snapshots"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM protocolo_anexos"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM chat_conversations"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM chat_participants"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM direct_messages"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM direct_message_attachments"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM feriados"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM protocolo_modelos"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM notificacoes"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM password_reset_tokens"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM direct_message_reactions"
        ).scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT prioridade, sla_paused_seconds, csat_nota FROM protocolos WHERE id = 42"
        ).one() == ("normal", 0, None)
        assert connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).scalar_one() == "0020_chat_v2"
