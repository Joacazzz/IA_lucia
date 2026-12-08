"""Importa registros de um backup SQLite para o PostgreSQL configurado."""
import argparse
import datetime as dt
import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text

from ..db import database
from ..db.models import Attendant, Department, Protocol, User

_TABLES = {
    "usuarios": (
        User,
        (
            "id", "nome", "sobrenome", "email", "telefone", "cpf",
            "senha_hash", "papel", "departamento_chave", "ativo", "criado_em",
        ),
    ),
    "departamentos": (
        Department,
        ("id", "chave", "nome", "icone", "ramal", "email", "horario", "descricao", "sla_horas", "ativo"),
    ),
    "protocolos": (
        Protocol,
        (
            "id", "numero", "departamento_chave", "nome_solicitante", "contato",
            "descricao", "status", "criado_em", "atualizado_em",
            "assigned_atendente_id", "assigned_atendente_nome", "sla_horas",
            "sla_due_at", "resolvido_em", "cancelado_em",
        ),
    ),
    "atendentes": (
        Attendant,
        ("id", "nome", "email", "departamento_chave", "ativo"),
    ),
}
_DATE_FIELDS = {
    "criado_em", "atualizado_em", "sla_due_at", "resolvido_em", "cancelado_em",
}
_BOOL_FIELDS = {"ativo"}


def _convert_value(field: str, value):
    if value is None:
        return None
    if field in _DATE_FIELDS:
        parsed = dt.datetime.fromisoformat(value) if isinstance(value, str) else value
        if parsed.tzinfo is not None:
            return parsed.astimezone(dt.timezone.utc).replace(tzinfo=None)
        return parsed
    if field in _BOOL_FIELDS:
        return bool(value)
    return value


def migrate(source: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"Arquivo SQLite não encontrado: {source}")

    project_root = Path(__file__).resolve().parents[2]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("script_location", str(project_root / "alembic"))
    with database.engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

    with sqlite3.connect(source) as sqlite_db:
        sqlite_db.row_factory = sqlite3.Row
        tables = {
            row[0]
            for row in sqlite_db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        found_tables = tables.intersection(_TABLES)
        if not found_tables:
            raise RuntimeError("O arquivo não contém tabelas reconhecidas da Lucía.")

        with database.SessionLocal.begin() as db:
            if any(
                db.scalar(select(func.count()).select_from(model))
                for model, _ in _TABLES.values()
            ):
                raise RuntimeError(
                    "O PostgreSQL de destino não está vazio; a importação foi cancelada."
                )

            for table, (model, fields) in _TABLES.items():
                if table not in tables:
                    continue
                columns = {
                    row[1]
                    for row in sqlite_db.execute(f"PRAGMA table_info({table})")
                }
                selected = [field for field in fields if field in columns]
                if "id" not in selected:
                    raise RuntimeError(f"A tabela {table} não possui a coluna id.")

                records = []
                for row in sqlite_db.execute(
                    f"SELECT {', '.join(selected)} FROM {table}"
                ):
                    values = {
                        field: _convert_value(field, row[field])
                        for field in selected
                    }
                    if table == "protocolos":
                        values["departamento_origem_chave"] = values["departamento_chave"]
                        values["legacy_nome_solicitante"] = values.pop(
                            "nome_solicitante", None
                        )
                        values["legacy_contato"] = values.pop("contato", None)
                        values["legacy_assigned_atendente_id"] = values.pop(
                            "assigned_atendente_id", None
                        )
                        values["legacy_assigned_atendente_nome"] = values.pop(
                            "assigned_atendente_nome", None
                        )
                        legacy_attendant_id = values["legacy_assigned_atendente_id"]
                        if legacy_attendant_id is not None and "atendentes" in tables:
                            attendant = sqlite_db.execute(
                                "SELECT email FROM atendentes WHERE id = ?",
                                (legacy_attendant_id,),
                            ).fetchone()
                            if attendant and attendant["email"]:
                                responsible = db.scalar(
                                    select(User).where(
                                        func.lower(User.email)
                                        == attendant["email"].strip().lower()
                                    )
                                )
                                if responsible:
                                    values["responsavel_user_id"] = responsible.id
                                    values["responsavel_nome"] = responsible.nome
                    records.append(model(**values))
                db.add_all(records)
                db.flush()
                if records and database.engine.dialect.name == "postgresql":
                    db.execute(text(
                        "SELECT setval(pg_get_serial_sequence(:table, 'id'), "
                        "COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) "
                        f"FROM {table}"
                    ), {"table": table})
                print(f"{table}: {len(records)} registro(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite_file", type=Path, help="Caminho para o backup SQLite")
    args = parser.parse_args()
    migrate(args.sqlite_file)


if __name__ == "__main__":
    main()
