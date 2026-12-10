"""Pantalla de inicio «Qué atender hoy»: un semáforo por camión, en lenguaje de taller.
Usa las mismas alertas de la pestaña de alertas; no calcula nada nuevo ni inventa datos."""
from __future__ import annotations
import html
import pandas as pd
import streamlit as st
import alertas as alr

ESTADOS = {
    'rojo': ('Atender pronto', 'Tiene al menos una alerta alta'),
    'amarillo': ('Revisar esta semana', 'Tiene alertas medias y ninguna alta'),
    'gris': ('Sin datos recientes', 'Sin alertas altas ni medias y sin trabajos registrados en 90 días'),
    'verde': ('Sin pendientes', 'No tiene alertas altas ni medias'),
}
_ORDEN = {'rojo': 0, 'amarillo': 1, 'gris': 2, 'verde': 3}
DIAS_SIN_DATOS = 90


def semaforo(mant: pd.DataFrame, alertas: pd.DataFrame, corte) -> list[dict]:
    """Una fila por camión: estado, motivo principal, qué hacer, último trabajo y trabajos de los últimos 90 días.
    Reglas: rojo si tiene una alerta alta; amarillo si su alerta más grave es media; gris si no tiene alertas altas ni medias y lleva 90 días sin trabajos
    registrados; verde en los demás casos. Sin trabajos en 90 días se muestra como nota, sin ocultar una alerta."""
    ev = alr._eventos(mant)
    corte = pd.Timestamp(corte)
    filas = []
    for cam in sorted(mant.camion_id.unique()):
        a = alertas[alertas.camion_id == cam] if len(alertas) else alertas
        altas = a[a.severidad == 'Alta'] if len(a) else a
        medias = a[a.severidad == 'Media'] if len(a) else a
        e = ev[ev.camion_id == cam]
        n90 = int((e.fecha > corte - pd.Timedelta(days=DIAS_SIN_DATOS)).sum())
        # el estado es la alerta más grave del camión (así Inicio nunca contradice a Alertas); «sin trabajos en 90 días» solo es una nota
        if len(altas):
            estado, top = 'rojo', altas.iloc[0]
        elif len(medias):
            estado, top = 'amarillo', medias.iloc[0]
        elif n90 == 0:
            estado, top = 'gris', None
        else:
            estado, top = 'verde', None
        filas.append(dict(camion=cam, estado=estado, motivo=None if top is None else top.detalle, accion=None if top is None else top.accion,
                          tipo=None if top is None else top.tipo, pendientes=int(len(altas) + len(medias)),
                          ultimo=e.fecha.max() if len(e) else None, n90=n90))
    return sorted(filas, key=lambda f: (_ORDEN[f['estado']], -f['pendientes'], f['camion']))


def _tarjeta(f: dict, fecha_txt) -> str:
    e = html.escape
    nombre, _ = ESTADOS[f['estado']]
    if f['estado'] == 'gris':
        cuerpo = '<p>No hay trabajos registrados en los últimos 90 días.</p><small>Confirma si el camión está parado o si falta capturar sus trabajos.</small>'
    elif f['motivo']:
        cuerpo = f'<p>{e(str(f["motivo"]))}</p><small>Qué hacer: {e(str(f["accion"]))}</small>'
    else:
        cuerpo = '<p>No hay alertas altas ni medias para este camión.</p><small>Sigue con el servicio normal.</small>'
    if f['estado'] in ('rojo', 'amarillo') and f['n90'] == 0:
        cuerpo += '<small>Además: no hay trabajos registrados en los últimos 90 días; confirma si falta capturarlos.</small>'
    ult = fecha_txt(f['ultimo']) if f['ultimo'] is not None else 'sin fecha'
    return (f'<div class="mt-truck mt-truck-{f["estado"]}"><div class="mt-truck-top"><i></i><b>{e(f["camion"])}</b><span>{e(nombre)}</span></div>'
            f'{cuerpo}<div class="mt-truck-pie"><span>Último trabajo: <b>{e(ult)}</b></span><span>Trabajos en 90 días: <b>{f["n90"]}</b></span></div></div>')


def mostrar(mant: pd.DataFrame, alertas: pd.DataFrame, corte, fecha_txt) -> None:
    filas = semaforo(mant, alertas, corte)
    n = {k: sum(1 for f in filas if f['estado'] == k) for k in ESTADOS}
    st.subheader('Qué atender hoy')
    st.caption(f'Estado de cada camión a la fecha de corte {fecha_txt(corte)} (último dato registrado). Se calcula con las alertas de la bitácora; no depende de los filtros.')
    c = st.columns(4)
    for col, k in zip(c, ['rojo', 'amarillo', 'gris', 'verde']):
        with col:
            st.markdown(f'<div class="mt-semres mt-semres-{k}"><b>{n[k]}</b><span>{html.escape(ESTADOS[k][0])}</span></div>', unsafe_allow_html=True)
    urg = [f for f in filas if f['estado'] in ('rojo', 'amarillo')][:3]
    if urg:
        st.markdown('**Lo más urgente ahora**')
        for col, f in zip(st.columns(len(urg), gap='medium'), urg):
            with col:
                st.markdown(_tarjeta(f, fecha_txt), unsafe_allow_html=True)
        st.markdown('**El resto de la flota**')
    resto = [f for f in filas if f not in urg]
    for i in range(0, len(resto), 2):
        for col, f in zip(st.columns(2, gap='medium'), resto[i:i + 2]):
            with col:
                st.markdown(_tarjeta(f, fecha_txt), unsafe_allow_html=True)
    st.markdown('<div class="mt-notice"><b>Cómo leerlo.</b> Cada camión toma el color de su alerta más grave: rojo si tiene una alerta alta, amarillo si solo tiene medias. '
                'Gris: sin alertas altas ni medias y sin trabajos en 90 días, así que no se puede saber si está al día o si falta capturar. Son sugerencias para revisar, no fallas confirmadas: confírmalo con el taller. '
                'El detalle de cada alerta está en la pestaña Alertas y reportes.</div>', unsafe_allow_html=True)
    st.subheader('Ficha de un camión')
    cam = st.selectbox('Elige un camión', [f['camion'] for f in filas], key='inicio_camion', help='Muestra sus alertas y sus últimos trabajos registrados.')
    a = alertas[alertas.camion_id == cam] if len(alertas) else alertas
    if len(a):
        for _, r in a.iterrows():
            st.markdown(f'<div class="mt-alert mt-alert-{r.severidad.lower()}"><div class="mt-alert-top"><span class="mt-pill">{html.escape(r.severidad)}</span>'
                        f'<em>{html.escape(r.tipo)}</em></div><p>{html.escape(r.detalle)}</p><small>Qué hacer: {html.escape(r.accion)}</small></div>', unsafe_allow_html=True)
    else:
        st.info('Este camión no tiene alertas.')
    e = alr._eventos(mant)
    e = e[e.camion_id == cam].sort_values('fecha', ascending=False).head(8)
    if len(e):
        t = e[['fecha', 'sistema', 'componente', 'costo_mxn_intervencion']].rename(columns={'fecha': 'Fecha', 'sistema': 'Sistema', 'componente': 'Componente', 'costo_mxn_intervencion': 'Monto (MXN)'})
        t['Fecha'] = t['Fecha'].dt.strftime('%d/%m/%Y')
        st.markdown('**Últimos trabajos registrados**')
        st.dataframe(t.style.format({'Monto (MXN)': '{:,.0f}'}, na_rep='Sin dato'), hide_index=True, width='stretch')
