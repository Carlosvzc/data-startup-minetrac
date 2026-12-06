#!/usr/bin/env bash
# E5 · Conecta el tablero de la EC2 a la base de datos de ingesta para la demo en vivo (pestaña "Ingesta en vivo").
# Se ejecuta en AWS CloudShell (us-east-1), con tu usuario IAM (no la cuenta raiz), desde la carpeta donde descomprimiste minetrac_e5.zip:
#     bash e5_demo_vivo.sh
# SIN PROBAR en AWS desde el entorno de desarrollo: revisa la salida de cada paso. No cambia datos ni abre puertos.
set -euo pipefail
BUCKET="minetrac-reales-251869518832-20261026"; REGION="us-east-1"; INSTANCE="i-081fa473088bece22"
export AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""
ARN="$(aws sts get-caller-identity --query Arn --output text)"; echo "Identidad: $ARN"
case "$ARN" in *:root) echo "Usa un usuario IAM individual, no la cuenta raiz."; exit 1;; esac
[ -f deploy/minetrac.zip ] || { echo "Falta deploy/minetrac.zip: ejecuta el script desde la carpeta descomprimida."; exit 1; }

echo "1/4 Subiendo el paquete del tablero"
aws s3 cp deploy/minetrac.zip "s3://$BUCKET/deploy/minetrac.zip" --only-show-errors

echo "2/4 Comprobando que la instancia esta en linea en Systems Manager"
ST="$(aws ssm describe-instance-information --filters Key=InstanceIds,Values=$INSTANCE --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null || true)"
[ "$ST" = "Online" ] || { echo "La instancia no esta en linea (estado: $ST)."; exit 2; }

echo "3/4 Actualizando el tablero y conectandolo a PostgreSQL (la contrasena viene de Secrets Manager, no se escribe aqui)"
read -r -d '' REMOTO <<'SCRIPT' || true
set -e
D=$(systemctl show minetrac -p WorkingDirectory --value); cd "$D"
aws s3 cp s3://BUCKET_X/deploy/minetrac.zip app.zip --region REGION_X
unzip -oq app.zip && chown -R ec2-user:ec2-user "$D"
sudo -u ec2-user venv/bin/pip install -q -r requirements.txt
PW=$(aws secretsmanager get-secret-value --region REGION_X --secret-id minetrac/postgres --query SecretString --output text)
install -m 600 /dev/null /etc/minetrac-db.env
echo "DATABASE_URL=postgresql+psycopg://minetrac:${PW}@127.0.0.1:5432/minetrac" > /etc/minetrac-db.env
mkdir -p /etc/systemd/system/minetrac.service.d
printf '[Service]\nEnvironmentFile=/etc/minetrac-db.env\n' > /etc/systemd/system/minetrac.service.d/db.conf
systemctl daemon-reload && systemctl restart minetrac && sleep 6 && systemctl is-active minetrac
SCRIPT
REMOTO="${REMOTO//BUCKET_X/$BUCKET}"; REMOTO="${REMOTO//REGION_X/$REGION}"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":[sys.argv[1]]}))' "$REMOTO")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --comment 'Tablero MineTrac E5 ingesta en vivo' --parameters "$PARAMS" --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Estado:Status,Salida:StandardOutputContent,Error:StandardErrorContent}' --output text | tail -8

echo "4/4 Verificando"
IP="$(aws ec2 describe-instances --instance-ids "$INSTANCE" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
echo "HTTP $(curl -sk -o /dev/null -w '%{http_code}' --max-time 20 https://$IP/_stcore/health) en https://$IP/"
echo "Listo. Abre esa direccion, inicia sesion y entra a la pestana 'Ingesta en vivo'."
