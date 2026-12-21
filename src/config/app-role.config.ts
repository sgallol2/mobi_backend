/**
 * Process role (APP_ROLE). A single image runs in three modes (docs/architecture.md, "Process roles"):
 *   all    -> HTTP + Kafka consumers + background tasks. Default: local and tests.
 *   api    -> HTTP only. Several replicas behind the ALB.
 *   worker -> consumers and background tasks; over HTTP it only serves /health. One replica.
 * Never run several replicas in `all` mode: Kafka would rebalance and tasks would repeat.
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

/** Serves the application's HTTP routes (not just /health). */
export const servesHttp = (role: AppRole): boolean => role !== 'worker';

/** Runs Kafka consumers and scheduled tasks. */
export const runsBackground = (role: AppRole): boolean => role !== 'api';
