# MOBI backend

Backend monolitico modular en NestJS (TypeORM + PostgreSQL). Primera entrega: **usuarios,
autenticacion con Cognito y perfil de accesibilidad con consentimiento**. El modulo de
incidentes solo tiene su frontera reservada.

La arquitectura definitiva (monolito o microservicios) no esta decidida; los modulos estan
separados para poder extraerlos despues. Ver `docs/contract.md` (contrato y decisiones abiertas).

## Requisitos

Node 22, Docker, y (para Cognito) Terraform y AWS CLI con credenciales.

## Arranque local

```cmd
rem Completar COGNITO_* en el archivo .env (ver abajo).
copy .env.example .env
rem Postgres: bases user_incidents y user_incidents_test.
docker compose up -d
npm install
npm run migration:run
rem http://localhost:3000/health
npm run start:dev
```

> `user_incidents_test` solo se crea la primera vez que se crea el volumen de Postgres. Si el
> volumen ya existia: `docker compose exec postgres createdb -U mobi user_incidents_test`.

## Cognito

```cmd
cd infra/cognito
terraform init
terraform plan
terraform apply
rem Copiar el resultado a .env.
terraform output env_snippet
```

Sin atributos personalizados ni grupos: **el rol vive en la base de datos**. El flag
`enable_dev_auth_flow` (solo desarrollo) permite obtener tokens por CLI:

```cmd
set "POOL=user_pool_id"
set "CLIENT=app_client_id"

aws cognito-idp admin-create-user --user-pool-id %POOL% --username persona@ejemplo.com ^
  --user-attributes Name=email,Value=persona@ejemplo.com Name=email_verified,Value=true ^
  --message-action SUPPRESS
aws cognito-idp admin-set-user-password --user-pool-id %POOL% --username persona@ejemplo.com ^
  --password "Clave-de-prueba01" --permanent

rem El backend valida el ACCESS token.
aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH --client-id %CLIENT% ^
  --auth-parameters USERNAME=persona@ejemplo.com,PASSWORD=Clave-de-prueba01 ^
  --query "AuthenticationResult.AccessToken" --output text

curl -H "Authorization: Bearer ACCESS_TOKEN" http://localhost:3000/me
```

## Primer administrador

1. La persona inicia sesion y llama a `GET /me` una vez (se crea su perfil como `citizen`).
2. Obtener su `sub`: `aws cognito-idp admin-get-user --user-pool-id %POOL% --username correo@ejemplo.com`.
3. `npm run admin:promote -- "COGNITO_SUB"`. El script es idempotente y crea el perfil si no existia.

## Pruebas

```cmd
rem Unitarias (token, guards): no requieren base de datos.
npm test
rem Integracion: requieren Postgres (docker compose up -d).
npm run test:e2e
```

El e2e **destruye y recrea** `user_incidents_test` (`TEST_DATABASE_URL` para cambiarla). Firma
sus propios tokens con una llave local: no usa Cognito real.

## Estructura

```
src/modules/auth/           validacion de access token (JWKS), guards, aprovisionamiento perezoso
src/modules/users/          user_profile, /me, cambio de rol (solo admin)
src/modules/accessibility/  accessibility_profile + consent_record
src/modules/incidents/      frontera reservada (sin logica)
src/database/migrations/    esquema (synchronize apagado)
infra/                      OTP (EC2)      infra/cognito/   user pool y app client
scripts/promote-admin.ts    primer administrador
```
