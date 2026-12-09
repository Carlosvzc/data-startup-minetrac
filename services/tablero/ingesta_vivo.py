"""Pestaña «Ingesta en vivo» (E5): muestra lo que llega por la API de ingesta y procesa el worker, leyendo la base de datos.
Si no hay DATABASE_URL (por ejemplo, el tablero solo con S3), explica cómo conectarla y no falla."""
from __future__ import annotations
import os
import pandas as pd
import streamlit as st


def _motor():
    url = os.environ.get('DATABASE_URL')
    if not url:
        return None
    from sqlalchemy import create_engine
    return create_engine(url, future=True, pool_pre_ping=True)


def _leer(e):
    jobs = pd.read_sql('SELECT id, estado, archivo, filas_recibidas, filas_limpias, filas_rechazadas, creado, terminado FROM jobs ORDER BY creado DESC LIMIT 8', e)
    ev = pd.read_sql('SELECT equipo_id, fecha, sistema, tipo_evento, monto_mxn FROM eventos', e)
    return jobs, ev


PLANTILLA = 'equipo_id,fecha,sistema,tipo_evento,monto_mxn\nC1,2026-12-01,motor,servicio,1500\n'


def _subir(nombre, contenido):
    """Manda el archivo a la API de ingesta de este servidor. Devuelve (respuesta, error)."""
    clave = os.environ.get('INGESTA_API_KEY', '')
    if not clave:
        return None, 'Este servidor todavía no tiene configurada la clave de la API de ingesta.'
    import requests
    try:
        r = requests.post(os.environ.get('INGESTA_URL', 'http://127.0.0.1:8000').rstrip('/') + '/ingesta', headers={'X-API-Key': clave},
                          files={'archivo': (nombre, contenido, 'text/csv')}, timeout=30)
    except Exception:
        return None, 'No pudimos comunicarnos con el servicio de ingesta. Avisa al responsable.'
    if r.status_code >= 400:
        return None, 'El servicio rechazó el archivo (código ' + str(r.status_code) + '). Revisa que sea un CSV con las columnas de la plantilla.'
    return r.json(), None


def mostrar():
    st.subheader('Datos nuevos')
    st.caption('Sube aquí los trabajos nuevos. El sistema revisa cada fila, guarda las buenas y te dice cuáles no pudo usar; abajo ves el resultado en segundos.')
    with st.container(border=True):
        st.markdown('**Subir un archivo**')
        st.caption('Formato CSV con las columnas: equipo_id, fecha, sistema, tipo_evento, monto_mxn (el monto puede ir vacío). Máximo 5 MB.')
        st.download_button('Descargar plantilla de ejemplo', PLANTILLA.encode('utf-8'), 'plantilla_datos_nuevos.csv', 'text/csv', key='plantilla')
        arch = st.file_uploader('Archivo CSV', type=['csv'], key='subida_csv', label_visibility='collapsed')
        if st.button('Enviar al sistema', disabled=arch is None, key='subida_btn', type='primary'):
            if arch.size > 5 * 1024 * 1024:
                st.error('El archivo pesa más de 5 MB.')
            else:
                resp, err = _subir(arch.name, arch.getvalue())
                if err:
                    st.error(err)
                else:
                    st.success(f'Recibimos {resp.get("filas_recibidas", "?")} filas. En unos segundos aparecen abajo con cuántas quedaron limpias y cuántas se rechazaron.')
    try:
        e = _motor()
    except Exception:
        e = None
    if e is None:
        st.info('Esta instancia del tablero no está conectada a la base de datos de ingesta. Se conecta definiendo DATABASE_URL (misma variable que usan la API y el worker).')
        return

    @st.fragment(run_every=5)
    def panel():
        try:
            jobs, ev = _leer(e)
        except Exception:
            st.warning('No pudimos leer la base de datos de ingesta. Revisa que PostgreSQL esté arriba.')
            return
        c = st.columns(4)
        c[0].metric('Archivos recibidos', f'{len(jobs):,}', help='Últimos 8 archivos.')
        c[1].metric('Eventos limpios en la base', f'{len(ev):,}')
        c[2].metric('Camiones con eventos', f'{ev.equipo_id.nunique() if len(ev) else 0}')
        c[3].metric('Gasto en los eventos', '$' + f'{ev.monto_mxn.sum():,.0f}' if len(ev) else '$0')
        st.markdown('**Últimos archivos**')
        if jobs.empty:
            st.write('Todavía no llega ningún archivo. Sube uno a la API (`POST /ingesta`) y aparecerá aquí.')
        else:
            st.dataframe(jobs.rename(columns={'id': 'Archivo (id)', 'estado': 'Estado', 'archivo': 'Nombre', 'filas_recibidas': 'Recibidas', 'filas_limpias': 'Limpias',
                                              'filas_rechazadas': 'Rechazadas', 'creado': 'Llegó', 'terminado': 'Terminó'}), hide_index=True, width='stretch')
        if len(ev):
            por = ev.groupby('equipo_id').size().sort_values(ascending=False).rename('Eventos').reset_index().rename(columns={'equipo_id': 'Equipo'})
            st.markdown('**Eventos por equipo**')
            st.bar_chart(por, x='Equipo', y='Eventos', color='#2a6f97')
        st.caption('Se actualiza cada 5 segundos.')
    panel()
