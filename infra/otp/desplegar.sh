#!/usr/bin/env bash
# Despliega el motor de rutas en la cuenta de AWS de las credenciales vigentes. Se puede repetir: cada
# paso se salta lo que ya existe. Funciona en Git Bash (Windows), macOS y Linux.
#
#   ./infra/otp/desplegar.sh            todo: buckets, grafo, plan y apply (pide confirmacion)
#   ./infra/otp/desplegar.sh grafo      solo buckets y grafo
#   ./infra/otp/desplegar.sh plan       muestra que cambiaria, sin aplicar
#                                       (todo y plan aceptan opciones: todo -var instance_type=c7a.large)
#   ./infra/otp/desplegar.sh tunel      abre OTP de AWS en http://127.0.0.1:18090 (Ctrl+C para cerrar)
#   ./infra/otp/desplegar.sh registro   muestra el arranque de la EC2 y sus tiempos
#   ./infra/otp/desplegar.sh destruir   elimina la EC2 (pide confirmacion); el grafo sigue en S3
set -euo pipefail
cd "$(dirname "$0")/../.."
export AWS_REGION=us-east-1 AWS_PAGER="" PYTHONIOENCODING=utf-8
error() { echo "ERROR: $*" >&2; exit 1; }

for programa in aws terraform; do command -v "$programa" >/dev/null || error "falta $programa"; done
if command -v py >/dev/null; then PYTHON=(py -3); elif command -v python3 >/dev/null; then PYTHON=(python3); else error "falta Python 3"; fi
CUENTA=$(aws sts get-caller-identity --query Account --output text 2>/dev/null) ||
  error "credenciales de AWS vencidas o ausentes: copialas del Learner Lab (AWS Details -> AWS CLI) a ~/.aws/credentials"
CUENTA=${CUENTA//$'\r'/}
BUCKET=mobi-routing-$CUENTA
ESTADO=mobi-otp-tfstate-$CUENTA

# Los buckets se crean aqui y no en Terraform: el SCP del Learner Lab niega una lectura que Terraform hace.
crear_bucket() {
  if aws s3api head-bucket --bucket "$1" >/dev/null 2>&1; then return; fi
  echo "Creando el bucket $1"
  aws s3api create-bucket --bucket "$1" --region "$AWS_REGION" >/dev/null
  aws s3api put-public-access-block --bucket "$1" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
}
grafo() {
  crear_bucket "$BUCKET"
  "${PYTHON[@]}" ingestion/tools/routing_data/grafo_compartido.py construir-aws --bucket "$BUCKET"
}
tf() { terraform -chdir=infra/otp "$@"; }
iniciar() {
  crear_bucket "$ESTADO"
  tf init -input=false -reconfigure -backend-config="bucket=$ESTADO" >/dev/null
}
# Por etiqueta y no con Terraform: asi tunel y registro pueden correr a la vez en dos terminales.
instancia() {
  local id
  id=$(aws ec2 describe-instances --filters Name=tag:Name,Values=mobi-otp Name=instance-state-name,Values=running \
    --query 'Reservations[].Instances[].InstanceId' --output text)
  id=${id//$'\r'/}
  [ -n "$id" ] || error "no hay una EC2 de OTP encendida en esta cuenta"
  echo "$id"
}

echo "Cuenta de AWS: $CUENTA"
case "${1:-todo}" in
  todo)
    grafo
    iniciar
    tf apply "${@:2}"
    echo "La EC2 tarda unos minutos en quedar lista; revisala con: ./infra/otp/desplegar.sh registro"
    ;;
  grafo) grafo ;;
  plan) iniciar; tf plan "${@:2}" ;;
  tunel)
    ID=$(instancia)
    aws ssm start-session --target "$ID" --document-name AWS-StartPortForwardingSession \
      --parameters portNumber=8080,localPortNumber=18090
    ;;
  registro)
    ID=$(instancia)
    COMANDO=$(aws ssm send-command --instance-ids "$ID" --document-name AWS-RunShellScript \
      --parameters 'commands=["grep -E ^METRICA /var/log/otp-setup.log; tail -n 5 /var/log/otp-setup.log; docker stats --no-stream otp"]' \
      --query Command.CommandId --output text)
    COMANDO=${COMANDO//$'\r'/}
    aws ssm wait command-executed --command-id "$COMANDO" --instance-id "$ID" || true
    aws ssm get-command-invocation --command-id "$COMANDO" --instance-id "$ID" --query StandardOutputContent --output text
    ;;
  destruir) iniciar; tf destroy ;;
  *) error "opcion desconocida: $1 (todo, grafo, plan, tunel, registro, destruir)" ;;
esac
