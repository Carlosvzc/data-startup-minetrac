#!/usr/bin/env bash
# E5 · Crea la cuenta de acceso del tablero en la EC2 (MINETRAC_USUARIOS). Se ejecuta en CloudShell, con tu usuario IAM:
#     bash e5_acceso.sh
# Pide usuario y contrasena (minimo 10 caracteres). La contrasena no se imprime ni viaja en claro: solo se guarda su hash en la EC2.
set -euo pipefail
REGION="us-east-1"; INSTANCE="i-081fa473088bece22"; export AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""
[ -f deploy/minetrac.zip ] || { echo "Ejecuta el script desde la carpeta minetrac_e5."; exit 1; }
rm -rf /tmp/acc && mkdir /tmp/acc && unzip -oq deploy/minetrac.zip services/tablero/acceso.py -d /tmp/acc
read -r -p "Usuario: " U
LINEA="$(python3 - "$U" <<'PY'
import getpass, sys
sys.path.insert(0, '/tmp/acc/services/tablero')
import acceso
u = sys.argv[1].strip().lower()
c1, c2 = getpass.getpass('Contrasena: '), getpass.getpass('Repitela: ')
if c1 != c2 or len(c1) < 10:
    sys.exit('No coinciden o tienen menos de 10 caracteres.')
print(f'{u}:{acceso.hash_clave(c1)}')
PY
)"
B64="$(printf 'MINETRAC_USUARIOS="%s"\n' "$LINEA" | base64 -w0)"
REMOTO="set -e
umask 077
echo $B64 | base64 -d > /etc/minetrac-users.env
chmod 600 /etc/minetrac-users.env
mkdir -p /etc/systemd/system/minetrac.service.d
printf '[Service]\nEnvironmentFile=/etc/minetrac-users.env\n' > /etc/systemd/system/minetrac.service.d/usuarios.conf
systemctl daemon-reload && systemctl restart minetrac && sleep 6 && systemctl is-active minetrac"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":[sys.argv[1]]}))' "$REMOTO")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --comment 'Acceso tablero MineTrac' --parameters "$PARAMS" --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Estado:Status,Error:StandardErrorContent}' --output text | tail -3
rm -rf /tmp/acc
echo "Listo. Entra a https://$(aws ec2 describe-instances --instance-ids $INSTANCE --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)/ con ese usuario."
