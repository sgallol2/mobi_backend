# Contrato del modulo de usuarios (v0.1, provisional)

Todas las rutas exigen `Authorization: Bearer <access token de Cognito>`, salvo las marcadas
como publicas.
Los campos del API van en camelCase. Un token invalido o vencido responde `401` sin detalle.

## Endpoints

| Metodo y ruta | Rol | Descripcion |
|---|---|---|
| `GET /health` | publico | Estado del servicio y de la base de datos |
| `POST /journeys/plan` | cualquiera | Planifica una ruta y guarda el viaje como `PLANNED` (`journeyId`, `itineraryId`). Ver `src/modules/journeys/README.md` |
| `GET /legal/documents` | publico | Versiones vigentes: `{ termsOfService: { version }, personalDataPolicy: { version } }` |
| `GET /accessibility/policy` | publico | Version vigente de la politica de datos de accesibilidad: `{ version }` |
| `GET /me` | cualquiera (*) | Perfil de aplicacion. Se crea con rol `citizen` en la primera peticion. Incluye `registeredAt` |
| `PATCH /me` | cualquiera (*) | Solo `language` (`es`/`en`). Cualquier otro campo, incluido `role`, responde `400` |
| `PATCH /users/:id/role` | `admin` | `{ role: citizen \| reviewer \| admin }`. Registra `roleUpdatedBy/At`. `409` si deja el sistema sin admins |
| `POST /me/registration` | `citizen` (*) | Acepta terminos y politica de datos (ver Registro). `200` con el perfil |
| `PUT /me/accessibility-profile` | `citizen` | Crea o reemplaza el perfil (ver reglas) |
| `GET /me/accessibility-profile` | cualquiera | `404` = la persona no declaro necesidades (no significa "accesible") |
| `DELETE /me/accessibility-profile` | cualquiera | Revoca el consentimiento y borra el perfil. `204`, idempotente |
| `GET /me/consents` | cualquiera | Historial de consentimientos (mas reciente primero) |

(*) Rutas permitidas a un `citizen` con `registeredAt = null`. Cualquier otra ruta autenticada le
responde `403` con `{ code: "REGISTRATION_INCOMPLETE" }`. `reviewer` y `admin` no pasan por este registro.

### Registro (POST /me/registration)

```
{ acceptedTermsVersion: int >= 1, acceptedDataPolicyVersion: int >= 1 }
```

- Ambas versiones deben ser las vigentes (`TERMS_OF_SERVICE_VERSION`, `PERSONAL_DATA_POLICY_VERSION`);
  si no, `422` con `{ code: "LEGAL_VERSION_MISMATCH", currentVersions: { termsOfService, personalDataPolicy } }`
  y no se guarda nada.
- En una transaccion (con candado sobre la fila del usuario): una fila por documento en
  `legal_acceptance` y `user_profile.registered_at`. Idempotente: si ya estaba registrada responde
  `200` sin crear filas, tambien con peticiones simultaneas.
- `403` para `reviewer` y `admin`.
- La app pide terminos, luego el perfil de accesibilidad (opcional, con "Prefiero no compartirlo":
  son datos sensibles y no se puede condicionar el servicio a entregarlos, Decreto 1377 de 2013
  art. 6), luego crea la cuenta en Cognito. Nada se envia al backend hasta que la cuenta existe:
  tras confirmar el correo la app inicia sesion, llama a este endpoint y, si hay perfil, al PUT.

### Perfil de accesibilidad (PUT)

```
{ acceptedPolicyVersion?, mobilityMode, stepFreeRequired?, maxSlopePct?, maxWalkM?,
  transferTimeFactor?, audioGuidance?, highContrast? }
```

- PUT es reemplazo completo: los opcionales omitidos vuelven a su valor por defecto.
- Si no hay consentimiento vigente (primera vez o tras revocar), `acceptedPolicyVersion` debe
  ser la version vigente; si no, `422` con `{ code: "CONSENT_REQUIRED", currentPolicyVersion }`.
  El consentimiento y el perfil se crean en una sola transaccion.
- Con consentimiento vigente, `acceptedPolicyVersion` se ignora y no se duplica el consentimiento.
- Solo el rol `citizen` puede tener perfil (`403` para `reviewer` y `admin`).

## Reglas e invariantes

- **El rol es la base de datos**, nunca el token: claims o grupos de rol en el token se ignoran.
- Un consentimiento vigente como maximo por usuario y proposito (indice unico parcial).
- Revocar borra `accessibility_profile` y marca `revoked_at`; el registro de consentimiento se conserva.
- El cambio de rol esta serializado (candado de transaccion): no se puede quitar el ultimo admin
  ni siquiera con peticiones simultaneas.

## Decisiones de hoy

- Backend monolitico modular; el rol resuelto en el guard desde la base (sin gRPC ni cache).
- La regla "no hay perfil sin consentimiento" se aplica en el servicio (transaccion), **sin**
  `consent_id` en `accessibility_profile`: el diagrama enlaza el consentimiento al usuario.
- Cambios menores al diagrama, **por confirmar con el equipo**: CHECK sobre `role`;
  `role_updated_by` apunta al `user_id` interno (null si lo asigno el script); `updated_at` en
  `user_profile`; indice unico parcial de consentimiento vigente; `language` con valor por
  defecto `es`.
- Cognito: un solo user pool, cliente publico con PKCE, sin atributos personalizados ni grupos.

## Valores provisionales (el diagrama no los define)

- `mobilityMode`: `walking | wheelchair | walking_aid | other`.
- Rangos: `maxSlopePct` 0-30, `maxWalkM` 0-5000, `transferTimeFactor` 1-3 (por defecto 1).
- `TERMS_OF_SERVICE_VERSION=1` y `PERSONAL_DATA_POLICY_VERSION=1`: textos en borrador, pendientes
  de revision legal.
- `ACCESSIBILITY_POLICY_VERSION=1`: el texto de la politica y su version requieren revision legal
  (Ley 1581 de 2012; los datos de accesibilidad son sensibles).

## Decisiones abiertas

1. **Arquitectura**: monolito o microservicios. Si son microservicios, resolver como los demas
   servicios obtienen el rol (grupos de Cognito en el token, o gRPC/cache con evento `role_changed`).
2. **Notificaciones**: quien las envia y por que canal. Por eso no existe `notification_channels`.
   Correo, telefono y direccion no se guardan: el correo vive en Cognito.
3. **Outbox / eventos**: no implementado; depende de la decision 1 y de que exista un consumidor.
4. **Incidentes**: reportes, validacion de `target_id` contra Red de Transporte (aun no existe),
   adjuntos/fotos, duplicados, entidad incidente.
5. **Borrado de cuenta**: coordinar Cognito + base de datos + anonimizacion de reportes. Las FK de
   `consent_record` (sin cascada) obligan a decidir si el consentimiento se retiene o se borra.
6. **Cambio de version de politica o terminos**: hoy no se pide re-aceptacion a quien acepto una
   version anterior (el registro solo se completa una vez).
7. **Admin sin listado de usuarios**: para cambiar un rol hace falta el `user_id`; listar
   personas requiere decidir como se identifican (correo vive en Cognito).
8. **Personal con MFA**: pool separado implicaria identidad `(issuer, sub)`.
9. **Hosted UI de Cognito**: evaluar su accesibilidad con lectores de pantalla o construir
   pantallas propias con el SDK. CORS: `CORS_ORIGINS` (lista separada por comas; vacio = sin CORS, la app nativa no lo necesita).
10. **Cambiar el rol a no-citizen** no borra un perfil de accesibilidad existente.
