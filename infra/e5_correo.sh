#!/usr/bin/env bash
# E5 · Configura el envio de reportes por correo (Amazon SES) y deja a fabiola.vite@gmail.com como destinataria habitual.
# Ejecutar en CloudShell (us-east-1) con tu usuario IAM:  bash e5_correo.sh      SIN PROBAR en AWS desde el entorno de desarrollo.
# Antes: desplegar la version nueva del tablero con e5_mejoras.sh (trae el campo de destinatario prellenado).
# IMPORTANTE: SES esta en modo prueba; AWS manda un correo de verificacion al remitente y a la destinataria, y cada una debe abrir su enlace.
set -euo pipefail
REGION="us-east-1"; INSTANCE="i-081fa473088bece22"; PARA="fabiola.vite@gmail.com"
export AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""
case "$(aws sts get-caller-identity --query Arn --output text)" in *:root) echo "Usa un usuario IAM, no la cuenta raiz."; exit 1;; esac
read -r -p "Correo REMITENTE (el que enviara los reportes, ej. el tuyo): " DE
[[ "$DE" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || { echo "Correo no valido."; exit 1; }
echo "Se enviara un correo de verificacion de AWS a: $DE y a $PARA"
read -r -p "Escribe SI para continuar: " OK; [ "$OK" = "SI" ] || { echo "Cancelado."; exit 1; }
for C in "$DE" "$PARA"; do aws ses verify-email-identity --email-address "$C"; done
ACC="$(aws sts get-caller-identity --query Account --output text)"
PERFIL="$(aws ec2 describe-instances --instance-ids $INSTANCE --query 'Reservations[0].Instances[0].IamInstanceProfile.Arn' --output text | sed 's#.*/##')"
RN="$(aws iam get-instance-profile --instance-profile-name "$PERFIL" --query 'InstanceProfile.Roles[0].RoleName' --output text)"
POL="$(python3 -c 'import json,sys;a,r,d,p=sys.argv[1:];print(json.dumps({"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"ses:SendRawEmail","Resource":[f"arn:aws:ses:{r}:{a}:identity/{d}",f"arn:aws:ses:{r}:{a}:identity/{p}"]}]}))' "$ACC" "$REGION" "$DE" "$PARA")"
aws iam put-role-policy --role-name "$RN" --policy-name minetrac-ses-enviar --policy-document "$POL"
read -r -d '' REMOTO <<SCRIPT || true
set -e
umask 077
printf 'MINETRAC_CORREO=ses\nMINETRAC_CORREO_DE=$DE\nMINETRAC_CORREO_PARA=$PARA\nMINETRAC_DOMINIOS_PERMITIDOS=gmail.com\n' > /etc/minetrac-correo.env
chmod 600 /etc/minetrac-correo.env
mkdir -p /etc/systemd/system/minetrac.service.d
printf '[Service]\nEnvironmentFile=/etc/minetrac-correo.env\n' > /etc/systemd/system/minetrac.service.d/correo.conf
systemctl daemon-reload && systemctl restart minetrac && sleep 6 && systemctl is-active minetrac
SCRIPT
B64="$(printf '%s' "$REMOTO" | base64 -w0)"
PARAMS="$(python3 -c 'import json,sys;print(json.dumps({"commands":["echo "+sys.argv[1]+" | base64 -d > /tmp/correo.sh","bash /tmp/correo.sh"]}))' "$B64")"
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript --comment 'Correo MineTrac' --parameters "$PARAMS" --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Estado:Status,Error:StandardErrorContent}' --output text | tail -3
echo "Listo. Falta: abrir los enlaces de verificacion de AWS en $DE y en $PARA (revisar spam). Luego, en el tablero, pestana Alertas y reportes, el campo de destino ya trae $PARA."
