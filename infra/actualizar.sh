#!/usr/bin/env bash
# Actualiza el tablero en la EC2 con lo ultimo que haya en GitHub (rama main). Un solo comando, desde CloudShell (us-east-1):
#   curl -sL https://raw.githubusercontent.com/Carlosvzc/data-startup-minetrac/main/infra/actualizar.sh | bash
# La EC2 descarga el codigo directamente de GitHub (repositorio publico); no hay que subir zips.
# Conserva cuentas, conexion a PostgreSQL y correo ya configurados. Crea la clave de ingesta si aun no existe.
set -euo pipefail
REGION="us-east-1"; INSTANCE="i-081fa473088bece22"; REPO="Carlosvzc/data-startup-minetrac"
export AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""
case "$(aws sts get-caller-identity --query Arn --output text)" in *:root) echo "Usa un usuario IAM, no la cuenta raiz."; exit 1;; esac
ST="$(aws ssm describe-instance-information --filters Key=InstanceIds,Values=$INSTANCE --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null || true)"
[ "$ST" = "Online" ] || { echo "La instancia no esta en linea (estado: $ST). Enciendela en EC2 y espera 2 minutos."; exit 2; }
read -r -d '' REMOTO <<'SCRIPT' || true
set -e
D=$(systemctl show minetrac -p WorkingDirectory --value); cd "$D"
rm -rf /tmp/mt && mkdir /tmp/mt && curl -sL --max-time 120 https://codeload.github.com/REPO_X/zip/refs/heads/main -o /tmp/mt/repo.zip
unzip -oq /tmp/mt/repo.zip -d /tmp/mt && R=$(ls -d /tmp/mt/*/ | head -1)
cp -r "$R"services/tablero/. services/tablero/
cp "$R"requirements.txt requirements.txt && cp -r "$R".streamlit/. .streamlit/
chown -R ec2-user:ec2-user "$D"
sudo -u ec2-user venv/bin/pip install -q -r requirements.txt
if [ ! -f /etc/minetrac-ingesta.env ]; then
  K=$(aws secretsmanager get-secret-value --region REGION_X --secret-id minetrac/api-key --query SecretString --output text)
  ( umask 077; printf 'INGESTA_API_KEY=%s\nINGESTA_URL=http://127.0.0.1:8000\n' "$K" > /etc/minetrac-ingesta.env )
  mkdir -p /etc/systemd/system/minetrac.service.d
  printf '[Service]\nEnvironmentFile=/etc/minetrac-ingesta.env\n' > /etc/systemd/system/minetrac.service.d/ingesta.conf
  systemctl daemon-reload
fi
systemctl restart minetrac && sleep 6 && systemctl is-active minetrac
git_ref=$(curl -s https://api.github.com/repos/REPO_X/commits/main | grep -m1 '"sha"' | cut -c10-16); echo "Version instalada: $git_ref"
rm -rf /tmp/mt
SCRIPT
REMOTO="${REMOTO//REPO_X/$REPO}"; REMOTO="${REMOTO//REGION_X/$REGION}"
B64="$(printf '%s' "$REMOTO" | base64 -w0)"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":["echo "+sys.argv[1]+" | base64 -d > /tmp/act.sh","bash /tmp/act.sh"]}))' "$B64")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --comment 'Actualizar tablero desde GitHub' --parameters "$PARAMS" --timeout-seconds 600 --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Estado:Status,Salida:StandardOutputContent,Error:StandardErrorContent}' --output text | tail -6
IP="$(aws ec2 describe-instances --instance-ids $INSTANCE --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
echo "Listo: https://$IP/  (HTTP $(curl -sk -o /dev/null -w '%{http_code}' --max-time 20 https://$IP/_stcore/health))"
