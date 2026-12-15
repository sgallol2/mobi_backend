/**
 * Rol del proceso (APP_ROLE). Una sola imagen corre en tres modos (docs/architecture.md, "Roles del proceso"):
 *   all    -> HTTP + consumidores de Kafka + tareas en segundo plano. Valor por defecto: local y pruebas.
 *   api    -> solo HTTP. Varias replicas detras del ALB.
 *   worker -> consumidores y tareas en segundo plano; de HTTP solo /health. Una replica.
 * Nunca correr varias replicas en modo all: Kafka rebalancearia y las tareas se repetirian.
 */
export const APP_ROLES = ['all', 'api', 'worker'] as const;
export type AppRole = (typeof APP_ROLES)[number];

export function parseAppRole(value: unknown): AppRole {
  if (value === undefined || value === null || String(value).trim() === '') return 'all';
  const role = String(value).trim().toLowerCase();
  if (!(APP_ROLES as readonly string[]).includes(role)) {
    throw new Error(`APP_ROLE debe ser uno de: ${APP_ROLES.join(', ')} (recibido: '${String(value)}')`);
  }
  return role as AppRole;
}

/** Atiende las rutas HTTP de la aplicacion (no solo /health). */
export const servesHttp = (role: AppRole): boolean => role !== 'worker';

/** Corre consumidores de Kafka y tareas programadas. */
export const runsBackground = (role: AppRole): boolean => role !== 'api';
