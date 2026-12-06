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


def mostrar():
    st.subheader('Datos que llegan en vivo')
    st.caption('Cada archivo que se sube a la API de ingesta pasa por la cola, el worker lo limpia y aquí aparece en segundos.')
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
