# Lambdas de ingesta (paquete: ingestion/scripts/build_lambda.py) y disparador de EventBridge.

locals {
  config_uri      = "s3://${aws_s3_bucket.ingestion.id}/${aws_s3_object.config.key}"
  kafka_bootstrap = "${aws_instance.kafka.private_ip}:9092"
  handlers        = "ingestion.infrastructure.entrypoints.lambda_handler"
}

resource "aws_cloudwatch_log_group" "preparar" {
  name              = "/aws/lambda/${var.name}-preparar"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "tick" {
  name              = "/aws/lambda/${var.name}-tick"
  retention_in_days = 7
}

# Preparar: lee el CSV de S3 Raw una vez y deja particiones por hora en trabajo/.
# No necesita Kafka, pero corre en la VPC para usar el mismo endpoint de S3.
resource "aws_lambda_function" "preparar" {
  function_name    = "${var.name}-preparar"
  role             = data.aws_iam_role.lambda.arn
  runtime          = "python3.13"
  handler          = "${local.handlers}.handler_preparar"
  filename         = var.lambda_zip
  source_code_hash = filebase64sha256(var.lambda_zip)
  memory_size      = 2048
  timeout          = 600

  environment {
    variables = { CONFIG_URI = local.config_uri }
  }

  vpc_config {
    subnet_ids         = data.aws_subnets.default.ids
    security_group_ids = [aws_security_group.lambda.id]
  }

  depends_on = [aws_cloudwatch_log_group.preparar, aws_vpc_endpoint.s3]
}

# Tick: publica en Kafka lo que corresponde al minuto actual del reloj de replay.
resource "aws_lambda_function" "tick" {
  function_name    = "${var.name}-tick"
  role             = data.aws_iam_role.lambda.arn
  runtime          = "python3.13"
  handler          = "${local.handlers}.handler_tick"
  filename         = var.lambda_zip
  source_code_hash = filebase64sha256(var.lambda_zip)
  memory_size      = 512
  timeout          = 50 # menor que el intervalo del disparador

  environment {
    variables = {
      CONFIG_URI      = local.config_uri
      KAFKA_BOOTSTRAP = local.kafka_bootstrap
    }
  }

  vpc_config {
    subnet_ids         = data.aws_subnets.default.ids
    security_group_ids = [aws_security_group.lambda.id]
  }

  depends_on = [aws_cloudwatch_log_group.tick, aws_vpc_endpoint.s3]
}

resource "aws_lambda_invocation" "preparar" {
  count         = var.prepare_on_apply ? 1 : 0
  function_name = aws_lambda_function.preparar.function_name
  input         = jsonencode({})
  # Se vuelve a ejecutar si cambian los datos crudos, la configuracion o el codigo.
  triggers = {
    datos  = join(",", [for o in aws_s3_object.raw : o.source_hash])
    config = aws_s3_object.config.etag
    codigo = aws_lambda_function.preparar.source_code_hash
  }
}

# EventBridge activa una ejecucion acotada de Lambda cada minuto (seccion 6.3, paso 2).
resource "aws_cloudwatch_event_rule" "tick" {
  name                = "${var.name}-tick"
  description         = "Reloj de replay de telemetria"
  schedule_expression = "rate(1 minute)"
  state               = var.tick_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "tick" {
  rule  = aws_cloudwatch_event_rule.tick.name
  arn   = aws_lambda_function.tick.arn
  input = jsonencode({})
  retry_policy {
    maximum_retry_attempts       = 0 # el tick siguiente retoma desde el checkpoint
    maximum_event_age_in_seconds = 60
  }
}

resource "aws_lambda_permission" "tick" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.tick.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.tick.arn
}
