// ── Internal imports ────────────────────────────────────────────────────
import { parseAppRole } from './app-role.config';

/** Variables the app cannot start without. */
const REQUIRED = [
  'DATABASE_URL',
  'COGNITO_REGION',
  'COGNITO_USER_POOL_ID',
  'COGNITO_APP_CLIENT_ID',
] as const;

/** Current versions of the legal texts (optional, 1 by default). */
const POLICY_VERSIONS = [
  'ACCESSIBILITY_POLICY_VERSION',
  'TERMS_OF_SERVICE_VERSION',
  'PERSONAL_DATA_POLICY_VERSION',
] as const;

/** Optional Monitoring parameters: when present, they must be positive numbers. */
const POSITIVE_NUMBERS = ['MONITORING_SHAPE_TOLERANCE_M', 'MONITORING_FRESH_S', 'MONITORING_STALE_S'] as const;

export function validateEnv(config: Record<string, unknown>): Record<string, unknown> {
  const missing = REQUIRED.filter((key): boolean => !config[key] || String(config[key]).trim() === '');

  if (missing.length > 0) {
    throw new Error(`Faltan variables de entorno: ${missing.join(', ')}`);
  }

  for (const key of POLICY_VERSIONS) {
    const version = config[key];

    if (version !== undefined && !/^[1-9][0-9]*$/.test(String(version))) {
      throw new Error(`${key} debe ser un entero positivo`);
    }
  }

  // Throws if the value is not all, api or worker
  parseAppRole(config.APP_ROLE);

  for (const key of POSITIVE_NUMBERS) {
    const value = config[key];
    if (value === undefined) continue;

    const parsed = Number(value);

    if (String(value).trim() === '' || !Number.isFinite(parsed) || parsed <= 0) {
      throw new Error(`${key} debe ser un numero positivo`);
    }
  }

  // Opcional: sin PHOTON_URL los endpoints de geocodificacion responden 503
  if (config.PHOTON_URL && !/^https?:\/\//.test(String(config.PHOTON_URL))) {
    throw new Error('PHOTON_URL debe ser una URL http(s)');
  }

  // Opcional: sin OTP_BASE_URL la planificacion de rutas responde 503
  if (config.OTP_BASE_URL && !/^https?:\/\//.test(String(config.OTP_BASE_URL))) {
    throw new Error('OTP_BASE_URL debe ser una URL http(s)');
  }
  if (config.OTP_MAX_CONCURRENT !== undefined && !/^[1-9][0-9]*$/.test(String(config.OTP_MAX_CONCURRENT))) {
    throw new Error('OTP_MAX_CONCURRENT debe ser un entero positivo');
  }

  return config;
}
