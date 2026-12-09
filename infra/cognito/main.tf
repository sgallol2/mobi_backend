data "aws_caller_identity" "current" {}

# Un user pool unico (ciudadania y personal). El rol vive en la base de datos de la
# aplicacion, NO en Cognito: sin grupos ni atributos personalizados (estos ultimos
# no se pueden eliminar una vez creados).
resource "aws_cognito_user_pool" "main" {
  name                     = "${var.name}-users"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  mfa_configuration        = "OFF" # MFA para personal: pool aparte, decision pendiente
  deletion_protection      = var.deletion_protection

  password_policy {
    minimum_length    = 10
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = false
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  # Remitente por defecto de Cognito: suficiente para desarrollo (limite diario bajo).
  # Para el piloto: Amazon SES.
  email_configuration {
    email_sending_account = "COGNITO_DEFAULT"
  }
}

# Cliente publico (sin secreto) para app web/movil: authorization code + PKCE.
resource "aws_cognito_user_pool_client" "app" {
  name         = "${var.name}-app"
  user_pool_id = aws_cognito_user_pool.main.id

  generate_secret = false

  explicit_auth_flows = concat(
    ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_SRP_AUTH"],
    var.enable_dev_auth_flow ? ["ALLOW_USER_PASSWORD_AUTH"] : [],
  )

  supported_identity_providers         = ["COGNITO"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  callback_urls                        = var.callback_urls
  logout_urls                          = var.logout_urls

  access_token_validity  = 60
  id_token_validity      = 60
  refresh_token_validity = 30
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }

  enable_token_revocation       = true
  prevent_user_existence_errors = "ENABLED"
}

# Dominio de la Hosted UI (necesario para el flujo con PKCE sin construir pantalla propia).
# Su accesibilidad con lectores de pantalla esta por evaluar: ver docs/contract.md.
resource "aws_cognito_user_pool_domain" "main" {
  domain       = "${var.name}-users-${data.aws_caller_identity.current.account_id}"
  user_pool_id = aws_cognito_user_pool.main.id
}
