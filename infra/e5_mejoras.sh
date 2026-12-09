#!/usr/bin/env bash
# E5 · Sube la version mejorada del tablero (pantalla Inicio, pestanas reagrupadas, subida de archivos) a la EC2.
# Ejecutar en CloudShell (us-east-1), con tu usuario IAM, desde la carpeta donde descomprimiste minetrac_mejoras.zip:
#     bash e5_mejoras.sh
# SIN PROBAR en AWS desde el entorno de desarrollo. Conserva las cuentas y la conexion a PostgreSQL ya configuradas.
set -euo pipefail
BUCKET="minetrac-reales-251869518832-20261026"; REGION="us-east-1"; INSTANCE="i-081fa473088bece22"
export AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""
ARN="$(aws sts get-caller-identity --query Arn --output text)"; echo "Identidad: $ARN"
case "$ARN" in *:root) echo "Usa un usuario IAM individual, no la cuenta raiz."; exit 1;; esac
[ -f deploy/minetrac.zip ] || { echo "Falta deploy/minetrac.zip: ejecuta el script desde la carpeta descomprimida."; exit 1; }
echo "1/3 Subiendo el paquete"; aws s3 cp deploy/minetrac.zip "s3://$BUCKET/deploy/minetrac.zip" --only-show-errors
ST="$(aws ssm describe-instance-information --filters Key=InstanceIds,Values=$INSTANCE --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null || true)"
[ "$ST" = "Online" ] || { echo "La instancia no esta en linea (estado: $ST)."; exit 2; }
echo "2/3 Actualizando el tablero y dandole la clave de la API para que pueda subir archivos"
read -r -d '' REMOTO <<'SCRIPT' || true
set -e
D=$(systemctl show minetrac -p WorkingDirectory --value); cd "$D"
aws s3 cp s3://BUCKET_X/deploy/minetrac.zip app.zip --region REGION_X
unzip -oq app.zip && chown -R ec2-user:ec2-user "$D"
sudo -u ec2-user venv/bin/pip install -q -r requirements.txt
K=$(aws secretsmanager get-secret-value --region REGION_X --secret-id minetrac/api-key --query SecretString --output text)
umask 077
printf 'INGESTA_API_KEY=%s\nINGESTA_URL=http://127.0.0.1:8000\n' "$K" > /etc/minetrac-ingesta.env
chmod 600 /etc/minetrac-ingesta.env
mkdir -p /etc/systemd/system/minetrac.service.d
printf '[Service]\nEnvironmentFile=/etc/minetrac-ingesta.env\n' > /etc/systemd/system/minetrac.service.d/ingesta.conf
systemctl daemon-reload && systemctl restart minetrac && sleep 6 && systemctl is-active minetrac
SCRIPT
REMOTO="${REMOTO//BUCKET_X/$BUCKET}"; REMOTO="${REMOTO//REGION_X/$REGION}"
B64="$(printf '%s' "$REMOTO" | base64 -w0)"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":["echo "+sys.argv[1]+" | base64 -d > /tmp/mej.sh","bash /tmp/mej.sh"]}))' "$B64")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --comment 'Tablero MineTrac mejorado' --parameters "$PARAMS" --timeout-seconds 600 --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Estado:Status,Salida:StandardOutputContent,Error:StandardErrorContent}' --output text | tail -8
echo "3/3 Verificando"
IP="$(aws ec2 describe-instances --instance-ids $INSTANCE --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
echo "HTTP $(curl -sk -o /dev/null -w '%{http_code}' --max-time 20 https://$IP/_stcore/health) en https://$IP/"
echo "Listo. Abre esa direccion, inicia sesion y revisa la pestana Inicio y Datos nuevos."
