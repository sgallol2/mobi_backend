import { parseAppRole } from './app-role';

const REQUIRED = [
  'DATABASE_URL',
  'COGNITO_REGION',
  'COGNITO_USER_POOL_ID',
  'COGNITO_APP_CLIENT_ID',
] as const;

/** Versiones vigentes de los textos legales (opcionales, 1 por defecto). */
const POLICY_VERSIONS = [
  'ACCESSIBILITY_POLICY_VERSION',
  'TERMS_OF_SERVICE_VERSION',
  'PERSONAL_DATA_POLICY_VERSION',
] as const;

/** Parametros opcionales de Monitoreo: si vienen, deben ser numeros positivos. */
const POSITIVE_NUMBERS = ['MONITORING_SHAPE_TOLERANCE_M', 'MONITORING_FRESH_S', 'MONITORING_STALE_S'] as const;

export function validateEnv(config: Record<string, unknown>): Record<string, unknown> {
  const missing = REQUIRED.filter((k) => !config[k] || String(config[k]).trim() === '');
  if (missing.length > 0) {
    throw new Error(`Faltan variables de entorno: ${missing.join(', ')}`);
  }
  for (const key of POLICY_VERSIONS) {
    const version = config[key];
    if (version !== undefined && !/^[1-9][0-9]*$/.test(String(version))) {
      throw new Error(`${key} debe ser un entero positivo`);
    }
  }
  parseAppRole(config.APP_ROLE); // lanza si el valor no es all, api o worker
  for (const key of POSITIVE_NUMBERS) {
    const value = config[key];
    if (value === undefined) continue;
    const n = Number(value);
    if (String(value).trim() === '' || !Number.isFinite(n) || n <= 0) {
      throw new Error(`${key} debe ser un numero positivo`);
    }
  }
  return config;
}

export function cognitoIssuer(region: string, userPoolId: string): string {
  return `https://cognito-idp.${region}.amazonaws.com/${userPoolId}`;
}
