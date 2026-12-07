#!/usr/bin/env bash
# E5 · Borra de la base de ingesta (PostgreSQL de la EC2) los archivos y eventos de PRUEBA, para que la demo arranque desde cero.
# Solo toca las tablas eventos y jobs de la ingesta; NO toca los datos reales del tablero (S3). Ejecutar en CloudShell: bash e5_limpiar_pruebas.sh
set -uo pipefail
INSTANCE="i-081fa473088bece22"; export AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
read -r -p "Esto borra TODOS los jobs y eventos de la base de ingesta (solo pruebas). Escribe BORRAR para continuar: " OK
[ "$OK" = "BORRAR" ] || { echo "Cancelado."; exit 1; }
CMD="$(aws ssm send-command --instance-ids "$INSTANCE" --document-name AWS-RunShellScript \
 --parameters 'commands=["docker exec infra-postgres-1 psql -U minetrac -d minetrac -c \"DELETE FROM eventos;\" -c \"DELETE FROM jobs;\" -c \"SELECT (SELECT count(*) FROM jobs) AS jobs, (SELECT count(*) FROM eventos) AS eventos;\""]' \
 --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$INSTANCE" --query '{Salida:StandardOutputContent,Error:StandardErrorContent}' --output text
