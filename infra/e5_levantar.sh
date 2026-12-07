#!/usr/bin/env bash
# E5 · Vuelve a levantar PostgreSQL, ingesta y worker en la EC2 (quedaron detenidos desde la ultima vez que se apago la instancia)
# y les pone reinicio automatico. Ejecutar en CloudShell: bash e5_levantar.sh   (no imprime contrasenas)
set -uo pipefail
INSTANCE="i-081fa473088bece22"; BUCKET="minetrac-reales-251869518832-20261026"
export AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
read -r -d '' REMOTO <<'SCRIPT' || true
set -u
/opt/minetrac/cargar_secretos.sh && echo "secretos cargados"
set -a; . /opt/minetrac/.env; set +a
export S3_BUCKET=BUCKET_X
cd /opt/minetrac-e2 || { echo "No existe /opt/minetrac-e2"; exit 1; }
docker-compose -f infra/docker-compose.aws.yml up -d postgres ingesta worker 2>&1 | tail -8
for c in $(docker ps -aq --filter name=infra-); do docker update --restart unless-stopped $c >/dev/null; done
sleep 12
echo "== contenedores =="; docker ps --format '{{.Names}} | {{.Status}}'
echo "== salud ingesta =="; curl -s --max-time 10 http://127.0.0.1:8000/salud; echo
D=$(systemctl show minetrac -p WorkingDirectory --value)
echo "== conexion del tablero =="
set -a; . /etc/minetrac-db.env; set +a
$D/venv/bin/python - <<'PY' 2>&1 | tail -3 | sed -E 's#://[^@]*@#://***@#g'
import os
from sqlalchemy import create_engine, text
with create_engine(os.environ['DATABASE_URL']).connect() as c:
    print('OK jobs:', c.execute(text('select count(*) from jobs')).scalar(), '| eventos:', c.execute(text('select count(*) from eventos')).scalar())
PY
SCRIPT
REMOTO="${REMOTO//BUCKET_X/$BUCKET}"
B64="$(printf '%s' "$REMOTO" | base64 -w0)"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":["echo "+sys.argv[1]+" | base64 -d > /tmp/lev.sh","bash /tmp/lev.sh"]}))' "$B64")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --parameters "$PARAMS" --timeout-seconds 300 --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Salida:StandardOutputContent,Error:StandardErrorContent}' --output text
