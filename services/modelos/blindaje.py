"""E4 · Validación honesta: backtesting walk-forward, red recurrente (GRU) y cadenas de Markov.
Todo se calcula con la bitácora real de los 7 camiones (serie semanal de intervenciones).

La guía pide comparar contra un modelo ingenuo estacional con lag 7 (mismo día de la semana pasada).
Como la serie del proyecto es semanal (ver E2/E3), 7 días equivalen a 1 semana: el ingenuo es y(t) = y(t-1 semana).
Además se reporta el promedio de las últimas 4 semanas, que es el ingenuo que se usó en E3."""
from __future__ import annotations
import warnings
import numpy as np
import pandas as pd

MIN_ENTRENAMIENTO = 52      # semanas mínimas para ajustar antes del primer pronóstico
ORDEN = (0, 1, 1)           # ARIMA elegido en E3


# ------------------------------------------------------------------ métricas
def mae(y, p): return float(np.mean(np.abs(np.asarray(y) - np.asarray(p))))
def rmse(y, p): return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(p)) ** 2)))


def _arima_pred(hist: pd.Series, h: int, orden=ORDEN) -> np.ndarray:
    from statsmodels.tsa.arima.model import ARIMA
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        ajuste = ARIMA(hist.values, order=orden, trend='c' if orden[1] == 0 else 'n').fit()
        return np.clip(ajuste.forecast(h), 0, None)


# ------------------------------------------------------------------ walk-forward
def walk_forward(serie: pd.Series, horizonte: int = 1, ventana: str = 'expansiva', ventana_semanas: int = MIN_ENTRENAMIENTO,
                 orden=ORDEN) -> pd.DataFrame:
    """Para cada origen t: ajusta con el pasado (expansivo o móvil), pronostica t+1..t+h y guarda el valor del paso h.
    Compara ARIMA con el ingenuo lag-1 semana (= lag 7 días) y con el promedio de 4 semanas."""
    y = serie.astype(float)
    filas = []
    for t in range(MIN_ENTRENAMIENTO, len(y) - horizonte + 1):
        hist = y.iloc[:t] if ventana == 'expansiva' else y.iloc[max(0, t - ventana_semanas):t]
        real = y.iloc[t + horizonte - 1]
        filas.append({'semana': y.index[t + horizonte - 1], 'real': real,
                      'arima': float(_arima_pred(hist, horizonte, orden)[-1]),
                      'ingenuo_lag7': float(hist.iloc[-1]),
                      'ingenuo_prom4': float(hist.iloc[-4:].mean())})
    return pd.DataFrame(filas)


def resumen_backtest(bt: pd.DataFrame) -> dict:
    out = {'n_ventanas': int(len(bt))}
    for m in ['arima', 'ingenuo_lag7', 'ingenuo_prom4']:
        out[f'mae_{m}'], out[f'rmse_{m}'] = mae(bt.real, bt[m]), rmse(bt.real, bt[m])
    e_a, e_n = np.abs(bt.real - bt.arima), np.abs(bt.real - bt.ingenuo_lag7)
    out['pct_ventanas_arima_gana_a_lag7'] = float(np.mean(e_a < e_n))
    out['mejora_mae_vs_lag7_pct'] = float((out['mae_ingenuo_lag7'] - out['mae_arima']) / out['mae_ingenuo_lag7'] * 100)
    out['mejora_mae_vs_prom4_pct'] = float((out['mae_ingenuo_prom4'] - out['mae_arima']) / out['mae_ingenuo_prom4'] * 100)
    out['supera_al_ingenuo'] = bool(out['mae_arima'] < out['mae_ingenuo_lag7'])
    return out


def prueba_dm(bt: pd.DataFrame, col_a='arima', col_b='ingenuo_lag7') -> dict:
    """Diebold-Mariano simplificada (horizonte 1, pérdida absoluta). p < 0.05 indica diferencia real entre modelos."""
    from scipy import stats
    d = np.abs(bt.real - bt[col_a]) - np.abs(bt.real - bt[col_b])
    n = len(d)
    estad = d.mean() / (d.std(ddof=1) / np.sqrt(n))
    return {'estadistico': float(estad), 'p_valor': float(2 * (1 - stats.norm.cdf(abs(estad)))), 'n': int(n)}


# ------------------------------------------------------------------ GRU
def _ventanas(valores: np.ndarray, retro: int):
    X = np.stack([valores[i:i + retro] for i in range(len(valores) - retro)])
    return X[..., None].astype('float32'), valores[retro:].astype('float32')


def _entrenar_gru(hist: np.ndarray, retro: int, epocas: int, semilla: int):
    import torch
    from torch import nn
    torch.manual_seed(semilla)
    mu, sd = hist.mean(), hist.std() or 1.0
    X, y = _ventanas((hist - mu) / sd, retro)

    class Red(nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(1, 16, batch_first=True)
            self.sal = nn.Linear(16, 1)

        def forward(self, x):
            o, _ = self.gru(x)
            return self.sal(o[:, -1]).squeeze(-1)

    red = Red()
    opt = torch.optim.Adam(red.parameters(), lr=0.01, weight_decay=1e-3)
    Xt, yt = torch.tensor(X), torch.tensor(y)
    for _ in range(epocas):
        opt.zero_grad()
        nn.functional.mse_loss(red(Xt), yt).backward()
        opt.step()
    return red, mu, sd


def walk_forward_gru(serie: pd.Series, retro: int = 8, epocas: int = 150, cada: int = 4, semillas=(0, 1, 2)) -> pd.DataFrame:
    """Walk-forward del GRU (horizonte 1 semana). Se reentrena cada `cada` semanas con todo el pasado y se promedian semillas.
    Solo ve datos anteriores al punto que predice (sin fuga hacia el futuro)."""
    import torch
    torch.set_num_threads(2)
    y = serie.astype(float).values
    preds, redes = [], []
    for t in range(MIN_ENTRENAMIENTO, len(y)):
        if (t - MIN_ENTRENAMIENTO) % cada == 0:
            redes = [_entrenar_gru(y[:t], retro, epocas, s) for s in semillas]
        ps = []
        for red, mu, sd in redes:
            ventana = torch.tensor(((y[t - retro:t] - mu) / sd).astype('float32')[None, :, None])
            with torch.no_grad():
                ps.append(float(red(ventana)) * sd + mu)
        preds.append(max(0.0, float(np.mean(ps))))
    return pd.DataFrame({'semana': serie.index[MIN_ENTRENAMIENTO:], 'real': y[MIN_ENTRENAMIENTO:], 'gru': preds})


# ------------------------------------------------------------------ Markov
def matriz_transicion(secuencias: list[list], estados: list) -> pd.DataFrame:
    """Estima P(i→j) = conteo(i→j) / conteo(i→·) a partir de secuencias observadas."""
    idx = {e: i for i, e in enumerate(estados)}
    c = np.zeros((len(estados), len(estados)))
    for sec in secuencias:
        for a, b in zip(sec[:-1], sec[1:]):
            c[idx[a], idx[b]] += 1
    filas = c.sum(axis=1, keepdims=True)
    p = np.divide(c, filas, out=np.zeros_like(c), where=filas > 0)
    return pd.DataFrame(p, index=estados, columns=estados), pd.DataFrame(c.astype(int), index=estados, columns=estados)


def distribucion_estacionaria(P: np.ndarray) -> np.ndarray:
    vals, vecs = np.linalg.eig(P.T)
    v = np.real(vecs[:, np.argmin(np.abs(vals - 1))])
    return v / v.sum()


def estados_mensuales(bitacora: pd.DataFrame) -> dict[str, list[str]]:
    """Estado de cada camión por mes según sus intervenciones: 'sin' (0), 'normal' (1) o 'intensivo' (2 o más)."""
    b = bitacora.drop_duplicates('evento_id').copy()
    b['mes'] = pd.to_datetime(b['fecha']).dt.to_period('M')
    meses = pd.period_range(b.mes.min(), b.mes.max(), freq='M')
    out = {}
    for cam, g in b.groupby('camion_id'):
        n = g.groupby('mes').size().reindex(meses, fill_value=0)
        out[cam] = ['sin' if v == 0 else 'normal' if v == 1 else 'intensivo' for v in n]
    return out


def secuencias_de_sistemas(bitacora: pd.DataFrame) -> list[list[str]]:
    """Sistema intervenido en cada visita, ordenado por fecha, para cada camión (cadena de ciclo de vida de averías)."""
    b = bitacora.sort_values(['camion_id', 'fecha', 'evento_id'])
    return [g['sistema'].tolist() for _, g in b.drop_duplicates(['evento_id', 'sistema']).groupby('camion_id') if len(g) > 1]


def prueba_markov_vs_independencia(conteos: pd.DataFrame) -> dict:
    """Chi-cuadrada de independencia sobre la tabla de conteos: ¿el estado siguiente depende del actual?"""
    from scipy.stats import chi2_contingency
    c = conteos.loc[conteos.sum(axis=1) > 0, conteos.sum(axis=0) > 0]
    chi, p, gl, _ = chi2_contingency(c.values)
    return {'chi2': float(chi), 'gl': int(gl), 'p_valor': float(p)}
