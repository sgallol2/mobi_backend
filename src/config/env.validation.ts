const REQUIRED = [
  'DATABASE_URL',
  'COGNITO_REGION',
  'COGNITO_USER_POOL_ID',
  'COGNITO_APP_CLIENT_ID',
] as const;

export function validateEnv(config: Record<string, unknown>): Record<string, unknown> {
  const missing = REQUIRED.filter((k) => !config[k] || String(config[k]).trim() === '');
  if (missing.length > 0) {
    throw new Error(`Faltan variables de entorno: ${missing.join(', ')}`);
  }
  const version = config.ACCESSIBILITY_POLICY_VERSION;
  if (version !== undefined && !/^[1-9][0-9]*$/.test(String(version))) {
    throw new Error('ACCESSIBILITY_POLICY_VERSION debe ser un entero positivo');
  }
  return config;
}

export function cognitoIssuer(region: string, userPoolId: string): string {
  return `https://cognito-idp.${region}.amazonaws.com/${userPoolId}`;
}
