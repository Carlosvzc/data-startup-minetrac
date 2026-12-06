"""Costo mensual de la nube y margen por cliente para 1, 10 y 100 clientes (E5).
Tarifas en USD, región us-east-1, de lista de AWS (verificar en AWS Pricing Calculator antes de contratar).
    python scripts/costos_saas.py
Cambia TARIFAS, ESCENARIOS, TIPO_CAMBIO o PRECIOS y vuelve a correrlo: se regeneran la tabla y la gráfica."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
HORAS = 730
TIPO_CAMBIO = 18.50                      # supuesto: MXN por USD
PRECIOS = {'Esencial': 990, 'Estándar': 1990, 'Pro': 2990}   # MXN al mes por cliente (sin IVA)
TARIFAS = {                              # USD
    't3.micro': 0.0104 * HORAS, 't3.medium': 0.0416 * HORAS, 't3.large': 0.0832 * HORAS,
    'ebs_gb': 0.08, 'ipv4': 0.005 * HORAS, 'kms_llave': 1.00, 'secreto': 0.40, 's3_gb': 0.023,
    'alb': 0.0225 * HORAS + 6.0,         # balanceador: tarifa fija + capacidad estimada
    'rds_t3_medium_multiaz': 0.136 * HORAS, 'rds_gb': 0.23, 'sqs_millon': 0.40,
}
ESCENARIOS = {
    1:   [('EC2 t3.micro (tablero, ingesta, worker y PostgreSQL en contenedor)', 'unica', 't3.micro', 1), ('Disco EBS 20 GB', 'ebs_gb', None, 20),
          ('IPv4 pública', 'ipv4', None, 1), ('Llave KMS', 'kms_llave', None, 1), ('Secretos (2)', 'secreto', None, 2), ('S3 (1 GB)', 's3_gb', None, 1), ('SQS (dentro del nivel gratuito)', 'sqs_millon', None, 0)],
    10:  [('EC2 t3.medium (todo el sistema)', 'unica', 't3.medium', 1), ('Disco EBS 60 GB', 'ebs_gb', None, 60), ('IPv4 pública', 'ipv4', None, 1),
          ('Llaves KMS (1 por cliente)', 'kms_llave', None, 10), ('Secretos (2)', 'secreto', None, 2), ('S3 (10 GB)', 's3_gb', None, 10), ('SQS (1 millón de mensajes)', 'sqs_millon', None, 1)],
    100: [('EC2 t3.large × 2 (tablero y workers)', 'unica', 't3.large', 2), ('Balanceador de carga (ALB)', 'alb', None, 1), ('RDS PostgreSQL db.t3.medium Multi-AZ', 'rds_t3_medium_multiaz', None, 1),
          ('Almacenamiento RDS 200 GB', 'rds_gb', None, 200), ('Disco EBS 2 × 30 GB', 'ebs_gb', None, 60), ('IPv4 públicas (2)', 'ipv4', None, 2),
          ('Llaves KMS (1 por cliente)', 'kms_llave', None, 100), ('Secretos (4)', 'secreto', None, 4), ('S3 (100 GB)', 's3_gb', None, 100), ('SQS (10 millones de mensajes)', 'sqs_millon', None, 10)],
}


def costo_escenario(n):
    filas = []
    for nombre, clave, tipo, cant in ESCENARIOS[n]:
        tarifa = TARIFAS[tipo] if clave == 'unica' else TARIFAS[clave]
        filas.append((nombre, round(tarifa * cant, 2)))
    return filas


def main():
    res = {'tipo_cambio_mxn_por_usd': TIPO_CAMBIO, 'precios_mxn': PRECIOS, 'escenarios': {}}
    for n in ESCENARIOS:
        f = costo_escenario(n)
        usd = sum(c for _, c in f)
        mxn = usd * TIPO_CAMBIO
        por_cliente = mxn / n
        margenes = {p: {'margen_mxn': round(v - por_cliente, 2), 'margen_pct': round(100 * (v - por_cliente) / v, 1)} for p, v in PRECIOS.items()}
        res['escenarios'][n] = {'detalle_usd': f, 'costo_usd': round(usd, 2), 'costo_mxn': round(mxn, 2), 'costo_por_cliente_mxn': round(por_cliente, 2), 'margen': margenes}
    # punto de equilibrio: clientes necesarios para cubrir la nube del escenario de 1 cliente con cada precio
    base = res['escenarios'][1]['costo_mxn']
    res['punto_equilibrio_clientes'] = {p: round(base / v, 2) for p, v in PRECIOS.items()}
    (ROOT / 'docs/e5_costos.json').write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding='utf-8')
    # gráfica
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'text.color': 'black', 'axes.labelcolor': 'black', 'xtick.color': 'black', 'ytick.color': 'black'})
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    ns = list(ESCENARIOS)
    ax[0].bar([str(n) for n in ns], [res['escenarios'][n]['costo_mxn'] for n in ns], color='#2a6f97')
    for i, n in enumerate(ns):
        ax[0].text(i, res['escenarios'][n]['costo_mxn'], f"${res['escenarios'][n]['costo_mxn']:,.0f}", ha='center', va='bottom', fontsize=9)
    ax[0].set_title('Costo mensual de la nube (MXN)'); ax[0].set_xlabel('Clientes'); ax[0].set_yscale('log')
    ax[1].bar([str(n) for n in ns], [res['escenarios'][n]['costo_por_cliente_mxn'] for n in ns], color='#f5a300')
    for i, n in enumerate(ns):
        v = res['escenarios'][n]['costo_por_cliente_mxn']; ax[1].text(i, v, f'${v:,.0f}', ha='center', va='bottom', fontsize=9)
    ax[1].set_title('Costo de nube por cliente (MXN al mes)'); ax[1].set_xlabel('Clientes')
    for a in ax:
        a.spines[['top', 'right']].set_visible(False)
    fig.tight_layout(); fig.savefig(ROOT / 'docs/evidencias/e5/costos.png', dpi=160); plt.close(fig)
    for n in ns:
        e = res['escenarios'][n]
        print(n, 'clientes:', f"{e['costo_usd']:.2f} USD = {e['costo_mxn']:.0f} MXN; por cliente {e['costo_por_cliente_mxn']:.0f}", {p: m['margen_mxn'] for p, m in e['margen'].items()})
    print(res['punto_equilibrio_clientes'])


if __name__ == '__main__':
    main()
