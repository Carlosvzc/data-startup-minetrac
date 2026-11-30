"""E4: reglas Pydantic de la ingesta. Bloquean anomalías lógicas y dejan pasar lo que el worker sabe corregir."""
import io
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from cola import ColaMemoria
from db import motor
import main as ingesta
from validacion import validar_filas

ENC = "equipo_id,fecha,sistema,tipo_evento,monto_mxn\n"


@pytest.fixture
def cliente(tmp_path):
    ingesta._estado.clear()
    ingesta._estado.update(motor=motor(f'sqlite:///{tmp_path}/t.db'), cola=ColaMemoria(max_intentos=3))
    return TestClient(ingesta.app)


def subir(c, cuerpo):
    return c.post('/ingesta', files={'archivo': ('x.csv', io.BytesIO((ENC + cuerpo).encode()), 'text/csv')})


def df(cuerpo):
    return pd.read_csv(io.StringIO(ENC + cuerpo), dtype=str)


@pytest.mark.parametrize('cuerpo,campo,motivo', [
    ('C1,2099-01-01,motor,falla,100\n', 'fecha', 'futuro'),
    ('C1,2010-05-01,motor,falla,100\n', 'fecha', '2015'),
    ('C1,no-es-fecha,motor,falla,100\n', 'fecha', 'no reconocida'),
    ('C1,2026-01-10,motor,falla,-50\n', 'monto_mxn', 'fuera de rango'),
    ('C1,2026-01-10,motor,falla,99999999\n', 'monto_mxn', 'fuera de rango'),
    ('C1,2026-01-10,motor,falla,mucho\n', 'monto_mxn', 'no numérico'),
    ('C1,2026-01-10,' + 'x' * 80 + ',falla,10\n', 'sistema', 'at most'),
])
def test_bloquea_anomalias_logicas(cliente, cuerpo, campo, motivo):
    errores = validar_filas(df(cuerpo))
    assert errores and errores[0]['campo'] == campo and motivo in errores[0]['motivo']
    r = subir(cliente, cuerpo)
    assert r.status_code == 422 and r.json()['detail']['errores'][0]['fila'] == 2


def test_deja_pasar_lo_que_el_worker_corrige(cliente):
    cuerpo = 'k-2,2026-01-11,Hidráulico,falla,\nXX,2026-01-12,motor,falla,10\nK1,2026-01-10,motor,falla,"$1,500"\n'
    assert validar_filas(df(cuerpo)) == []
    assert subir(cliente, cuerpo).status_code == 202


def test_reporta_fila_y_limita_errores():
    cuerpo = ''.join(f'C1,2099-01-{d:02d},motor,falla,1\n' for d in range(1, 29)) * 2
    errores = validar_filas(df(cuerpo), max_errores=20)
    assert len(errores) == 20 and errores[0]['fila'] == 2


# ---------------------------------------------------------------- API protegida (clave)
CUERPO_OK = 'C1,2026-01-10,motor,falla,100\n'


def test_sin_clave_configurada_en_local_abre(cliente, monkeypatch):
    monkeypatch.delenv('INGESTA_API_KEY', raising=False); monkeypatch.delenv('MINETRAC_ENTORNO', raising=False)
    assert subir(cliente, CUERPO_OK).status_code == 202


def test_con_clave_exige_encabezado(cliente, monkeypatch):
    monkeypatch.setenv('INGESTA_API_KEY', 'clave-de-prueba')
    assert subir(cliente, CUERPO_OK).status_code == 401
    r = cliente.post('/ingesta', files={'archivo': ('x.csv', io.BytesIO((ENC + CUERPO_OK).encode()), 'text/csv')}, headers={'X-API-Key': 'mala'})
    assert r.status_code == 401
    r = cliente.post('/ingesta', files={'archivo': ('x.csv', io.BytesIO((ENC + CUERPO_OK).encode()), 'text/csv')}, headers={'X-API-Key': 'clave-de-prueba'})
    assert r.status_code == 202
    assert cliente.get('/jobs/' + r.json()['job_id']).status_code == 401
    assert cliente.get('/salud').status_code == 200          # la verificación de salud queda abierta


def test_en_aws_sin_clave_falla_cerrado(cliente, monkeypatch):
    monkeypatch.delenv('INGESTA_API_KEY', raising=False); monkeypatch.setenv('MINETRAC_ENTORNO', 'aws')
    assert subir(cliente, CUERPO_OK).status_code == 503
