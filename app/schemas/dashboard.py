from typing import Optional

from pydantic import BaseModel, Field

from .protocolos import ProtocoloOut


class DiaTotal(BaseModel):
    data: str  # YYYY-MM-DD, no fuso configurado
    total: int


class ResumoOut(BaseModel):
    total: int
    por_status: dict[str, int]
    por_departamento: dict[str, int]
    ultimos_7_dias: list[DiaTotal]
    recentes: list[ProtocoloOut]
    atrasados: int
    atrasados_por_departamento: dict[str, int]
    tempo_medio_resolucao_horas: Optional[float] = None
    tempo_medio_por_departamento_horas: dict[str, float] = Field(default_factory=dict)
    csat_media: Optional[float] = None
    csat_total_avaliacoes: int = 0
    csat_taxa_satisfacao: Optional[float] = None
    csat_por_departamento: dict[str, float] = Field(default_factory=dict)
