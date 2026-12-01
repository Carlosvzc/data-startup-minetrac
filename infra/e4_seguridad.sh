#!/usr/bin/env bash
# E4 · Blindaje en AWS. Se ejecuta en CloudShell (us-east-1) con tu usuario IAM, NO con la cuenta raiz.
#   bash e4_seguridad.sh kms        # 1) llave KMS propia, cifrado en reposo (S3, SQS, EBS nuevos) y S3 solo por TLS
#   bash e4_seguridad.sh secretos   # 2) contrasena de PostgreSQL y clave de la API en Secrets Manager (nada en Git)
#   bash e4_seguridad.sh tls        # 3) proxy HTTPS en el puerto 443 (certificado autofirmado) hacia tablero y API
#   bash e4_seguridad.sh cerrar     # 4) grupo de seguridad: solo 443 abierto (se cierran 8000, 8010 y 8501)
#   bash e4_seguridad.sh estado     # muestra la evidencia (reglas del grupo, cifrado, secretos) para capturas
# Orden recomendado: kms -> secretos -> tls -> (probar https://IP) -> cerrar.  Despues de "cerrar" el tablero solo se ve por https.
set -euo pipefail
REGION=us-east-1; BUCKET=minetrac-reales-251869518832-20261026
INSTANCIA=i-081fa473088bece22; SG=sg-0bc78e52bd78c0572
export AWS_DEFAULT_REGION=$REGION AWS_PAGER=""
ARN=$(aws sts get-caller-identity --query Arn --output text); CUENTA=$(aws sts get-caller-identity --query Account --output text)
case "$ARN" in *:root) echo "Usa un usuario IAM individual, no la cuenta raiz."; exit 1;; esac
ssm() { local id est; id=$(aws ssm send-command --instance-ids $INSTANCIA --document-name AWS-RunShellScript --comment "$1" --parameters "commands=$2" --query Command.CommandId --output text)
  for i in $(seq 1 60); do sleep 5; est=$(aws ssm get-command-invocation --command-id "$id" --instance-id $INSTANCIA --query Status --output text 2>/dev/null || echo Pending)
    case "$est" in InProgress|Pending|Delayed) printf '.';; *) break;; esac; done; echo
  aws ssm get-command-invocation --command-id "$id" --instance-id $INSTANCIA --query '{Estado:Status,Salida:StandardOutputContent,Error:StandardErrorContent}' --output text | tail -12; }

case "${1:-}" in
kms)
  KEY=$(aws kms list-aliases --query "Aliases[?AliasName=='alias/minetrac'].TargetKeyId" --output text)
  if [ -z "$KEY" ] || [ "$KEY" = None ]; then
    KEY=$(aws kms create-key --description "MineTrac: cifrado en reposo" --query KeyMetadata.KeyId --output text)
    aws kms create-alias --alias-name alias/minetrac --target-key-id "$KEY"
  fi
  aws kms enable-key-rotation --key-id "$KEY"
  echo "Llave KMS: $KEY (rotacion anual activa)"
  aws s3api put-bucket-encryption --bucket $BUCKET --server-side-encryption-configuration \
    "{\"Rules\":[{\"ApplyServerSideEncryptionByDefault\":{\"SSEAlgorithm\":\"aws:kms\",\"KMSMasterKeyID\":\"$KEY\"},\"BucketKeyEnabled\":true}]}"
  aws s3api put-public-access-block --bucket $BUCKET --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  # TLS en transito: se niega cualquier peticion al bucket que no use HTTPS
  aws s3api put-bucket-policy --bucket $BUCKET --policy "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"SoloTLS\",\"Effect\":\"Deny\",\"Principal\":\"*\",\"Action\":\"s3:*\",\"Resource\":[\"arn:aws:s3:::$BUCKET\",\"arn:aws:s3:::$BUCKET/*\"],\"Condition\":{\"Bool\":{\"aws:SecureTransport\":\"false\"}}}]}"
  # El rol de la instancia necesita usar la llave para leer/escribir objetos cifrados
  ROL=$(aws ec2 describe-instances --instance-ids $INSTANCIA --query 'Reservations[0].Instances[0].IamInstanceProfile.Arn' --output text | sed 's#.*/##')
  RN=$(aws iam get-instance-profile --instance-profile-name "$ROL" --query 'InstanceProfile.Roles[0].RoleName' --output text)
  aws iam put-role-policy --role-name "$RN" --policy-name minetrac-kms --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"kms:Decrypt\",\"kms:Encrypt\",\"kms:GenerateDataKey\"],\"Resource\":\"arn:aws:kms:$REGION:$CUENTA:key/$KEY\"}]}"
  for q in minetrac-ingesta minetrac-ingesta-muertos; do U=$(aws sqs get-queue-url --queue-name $q --query QueueUrl --output text 2>/dev/null || true)
    [ -n "$U" ] && [ "$U" != None ] && aws sqs set-queue-attributes --queue-url "$U" --attributes KmsMasterKeyId=alias/minetrac && echo "Cola $q cifrada con KMS" || echo "(cola $q no encontrada: revisa el nombre con 'aws sqs list-queues')"; done
  aws ec2 enable-ebs-encryption-by-default >/dev/null && echo "Discos EBS nuevos: cifrados por defecto"
  echo "Listo: S3 con SSE-KMS, politica solo-TLS, SQS cifrada. (El disco raiz actual de la EC2 se cifraria al recrearla: queda como mejora documentada.)";;
secretos)
  aws secretsmanager describe-secret --secret-id minetrac/postgres >/dev/null 2>&1 || aws secretsmanager create-secret --name minetrac/postgres --kms-key-id alias/minetrac \
    --secret-string "$(aws secretsmanager get-random-password --password-length 32 --exclude-punctuation --query RandomPassword --output text)" >/dev/null
  aws secretsmanager describe-secret --secret-id minetrac/api-key >/dev/null 2>&1 || aws secretsmanager create-secret --name minetrac/api-key --kms-key-id alias/minetrac \
    --secret-string "$(aws secretsmanager get-random-password --password-length 40 --exclude-punctuation --query RandomPassword --output text)" >/dev/null
  RN=$(aws iam get-instance-profile --instance-profile-name "$(aws ec2 describe-instances --instance-ids $INSTANCIA --query 'Reservations[0].Instances[0].IamInstanceProfile.Arn' --output text | sed 's#.*/##')" --query 'InstanceProfile.Roles[0].RoleName' --output text)
  aws iam put-role-policy --role-name "$RN" --policy-name minetrac-secretos --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"secretsmanager:GetSecretValue\",\"Resource\":\"arn:aws:secretsmanager:$REGION:$CUENTA:secret:minetrac/*\"}]}"
  echo "Secretos creados: minetrac/postgres y minetrac/api-key (cifrados con KMS). No se imprimen ni se guardan en Git."
  echo "Para leer la clave de la API (solo tu): aws secretsmanager get-secret-value --secret-id minetrac/api-key --query SecretString --output text"
  echo "En la EC2 se cargan con: /opt/minetrac/cargar_secretos.sh (lo deja el paso 'tls'), que escribe /opt/minetrac/.env con permisos 600.";;
tls)
  # Script que corre DENTRO de la EC2 (se envia en base64 para no pelear con el escapado de comillas)
  read -r -d '' REMOTO <<'FIN' || true
set -e
# La t3.micro tiene 1 GB de RAM y se cuelga al instalar paquetes: se crea un swap de 1 GB antes
if ! swapon --show | grep -q swapfile; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
fi
dnf install -y --setopt=install_weak_deps=False nginx openssl >/dev/null
mkdir -p /etc/nginx/tls /opt/minetrac
[ -f /etc/nginx/tls/minetrac.crt ] || openssl req -x509 -nodes -newkey rsa:2048 -days 365 -subj /CN=minetrac \
  -keyout /etc/nginx/tls/minetrac.key -out /etc/nginx/tls/minetrac.crt
chmod 600 /etc/nginx/tls/minetrac.key
cat > /etc/nginx/conf.d/minetrac.conf <<'NGINX'
server {
  listen 443 ssl;
  ssl_certificate /etc/nginx/tls/minetrac.crt;
  ssl_certificate_key /etc/nginx/tls/minetrac.key;
  ssl_protocols TLSv1.2 TLSv1.3;
  location /api/    { proxy_pass http://127.0.0.1:8000/; client_max_body_size 5m; }
  location /modelos/ { proxy_pass http://127.0.0.1:8010/; }
  location / {
    proxy_pass http://127.0.0.1:8501; proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection upgrade;
    proxy_set_header Host $host; proxy_read_timeout 86400;
  }
}
NGINX
cat > /opt/minetrac/cargar_secretos.sh <<'SEC'
#!/bin/bash
set -e; umask 077; R=us-east-1
P=$(aws secretsmanager get-secret-value --region $R --secret-id minetrac/postgres --query SecretString --output text)
K=$(aws secretsmanager get-secret-value --region $R --secret-id minetrac/api-key --query SecretString --output text)
printf 'POSTGRES_PASSWORD=%s\nINGESTA_API_KEY=%s\n' "$P" "$K" > /opt/minetrac/.env
SEC
chmod 700 /opt/minetrac/cargar_secretos.sh
nginx -t
systemctl enable --now nginx
systemctl reload nginx
curl -sk -o /dev/null -w 'HTTPS local: %{http_code}\n' https://localhost/
FIN
  B64=$(printf '%s' "$REMOTO" | base64 -w0)
  ssm minetrac-e4-tls "[\"echo $B64 | base64 -d > /tmp/e4_tls.sh\",\"bash /tmp/e4_tls.sh\"]"
  IP=$(aws ec2 describe-instances --instance-ids $INSTANCIA --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
  aws ec2 authorize-security-group-ingress --group-id $SG --protocol tcp --port 443 --cidr 0.0.0.0/0 >/dev/null 2>&1 || echo "(443 ya estaba abierto)"
  echo "Prueba: https://$IP/  (el navegador avisara del certificado autofirmado: Avanzado > Continuar).";;
cerrar)
  for P in 8000 8010 8501 80; do aws ec2 revoke-security-group-ingress --group-id $SG --protocol tcp --port $P --cidr 0.0.0.0/0 >/dev/null 2>&1 && echo "Puerto $P cerrado" || echo "(puerto $P ya estaba cerrado)"; done
  aws ec2 describe-security-groups --group-ids $SG --query 'SecurityGroups[0].IpPermissions[].[IpProtocol,FromPort,ToPort,IpRanges[0].CidrIp]' --output table;;
estado)
  echo "== Grupo de seguridad =="; aws ec2 describe-security-groups --group-ids $SG --query 'SecurityGroups[0].IpPermissions[].[IpProtocol,FromPort,ToPort,IpRanges[0].CidrIp]' --output table
  echo "== Cifrado del bucket =="; aws s3api get-bucket-encryption --bucket $BUCKET --query 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault' --output table
  echo "== Rotacion de la llave =="; aws kms get-key-rotation-status --key-id "$(aws kms describe-key --key-id alias/minetrac --query KeyMetadata.KeyId --output text)" --output table
  echo "== Secretos (solo nombres) =="; aws secretsmanager list-secrets --query 'SecretList[?starts_with(Name,`minetrac/`)].[Name,KmsKeyId]' --output table;;
*) sed -n 2,9p "$0";;
esac
