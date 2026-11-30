"""E4 · Validación de datos en la ingesta con Pydantic.
Bloquea anomalías LÓGICAS (cosas que no pueden ser verdad) antes de encolar el archivo:
fechas futuras o anteriores a 2015, montos negativos o por encima del tope, textos desmedidos.
Los problemas de FORMATO (mayúsculas, sinónimos, duplicados, ID mal escrito) los sigue corrigiendo el worker (E2),
porque ahí se reportan como filas rechazadas con su motivo."""
from __future__ import annotations
import re
from datetime import date
from typing import Optional
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MONTO_MAX = 5_000_000.0
FECHA_MIN = date(2015, 1, 1)


class EventoEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='ignore')
    equipo_id: str = Field(min_length=1, max_length=20)
    fecha: date
    sistema: Optional[str] = Field(default=None, max_length=60)
    tipo_evento: Optional[str] = Field(default=None, max_length=60)
    monto_mxn: Optional[float] = None

    @field_validator('fecha', mode='before')
    @classmethod
    def _fecha(cls, v):
        d = pd.to_datetime(v, errors='coerce')
        if pd.isna(d):
            d = pd.to_datetime(v, errors='coerce', dayfirst=True)
        if pd.isna(d):
            raise ValueError('fecha no reconocida')
        return d.date()

    @field_validator('fecha')
    @classmethod
    def _rango_fecha(cls, v: date):
        if v > date.today():
            raise ValueError('fecha en el futuro')
        if v < FECHA_MIN:
            raise ValueError('fecha anterior a 2015')
        return v

    @field_validator('monto_mxn', mode='before')
    @classmethod
    def _monto(cls, v):
        if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == '':
            return None
        try:
            return float(re.sub(r'[\$,\s]', '', str(v)))
        except ValueError:
            raise ValueError('monto no numérico')

    @field_validator('monto_mxn')
    @classmethod
    def _rango_monto(cls, v):
        if v is not None and not 0 <= v <= MONTO_MAX:
            raise ValueError(f'monto fuera de rango (0 a {MONTO_MAX:,.0f})')
        return v


def validar_filas(df: pd.DataFrame, max_errores: int = 20) -> list[dict]:
    """Devuelve la lista de errores lógicos (fila, campo, motivo). Lista vacía = archivo aceptable."""
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    errores: list[dict] = []
    for i, fila in enumerate(df.to_dict('records'), start=2):         # fila 1 = encabezado
        fila = {k: (None if (isinstance(v, float) and pd.isna(v)) else v) for k, v in fila.items()}
        try:
            EventoEntrada(**fila)
        except ValidationError as exc:
            for e in exc.errors():
                errores.append({'fila': i, 'campo': '.'.join(map(str, e['loc'])) or 'fila', 'motivo': e['msg'].replace('Value error, ', '')})
        if len(errores) >= max_errores:
            break
    return errores[:max_errores]
