#!/usr/bin/env bash
# E5 · Diagnostico de la conexion tablero -> PostgreSQL en la EC2. Ejecutar en CloudShell: bash e5_diagnostico.sh
# No imprime contrasenas.
set -uo pipefail
INSTANCE="i-081fa473088bece22"; export AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
read -r -d '' REMOTO <<'SCRIPT' || true
echo "== contenedores =="; docker ps -a --format '{{.Names}} | {{.Status}}' 2>&1 | head
echo "== puertos =="; ss -ltn | grep -E ':5432|:8000' || echo "nada escuchando en 5432/8000"
D=$(systemctl show minetrac -p WorkingDirectory --value)
echo "== driver =="; $D/venv/bin/python -c "import psycopg,sqlalchemy;print('psycopg',psycopg.__version__)" 2>&1 | tail -1
echo "== variable =="; grep -c DATABASE_URL /etc/minetrac-db.env; systemctl show minetrac -p Environment -p EnvironmentFiles | sed -E 's/MINETRAC_USUARIOS=[^ ]*/MINETRAC_USUARIOS=***/'
echo "== conexion =="
set -a; . /etc/minetrac-db.env; set +a
$D/venv/bin/python - <<'PY' 2>&1 | tail -3 | sed -E 's#://[^@]*@#://***@#g'
import os
from sqlalchemy import create_engine, text
e = create_engine(os.environ['DATABASE_URL'])
with e.connect() as c:
    print('jobs:', c.execute(text('select count(*) from jobs')).scalar(), '| eventos:', c.execute(text('select count(*) from eventos')).scalar())
PY
SCRIPT
B64="$(printf '%s' "$REMOTO" | base64 -w0)"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":["echo "+sys.argv[1]+" | base64 -d > /tmp/diag.sh","bash /tmp/diag.sh"]}))' "$B64")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --parameters "$PARAMS" --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Salida:StandardOutputContent,Error:StandardErrorContent}' --output text
