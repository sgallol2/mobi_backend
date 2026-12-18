// Se ejecuta antes de importar AppModule (ConfigModule valida el entorno al importarse).
process.env.DATABASE_URL =
  process.env.TEST_DATABASE_URL ?? 'postgres://mobi:mobi_dev@localhost:5432/user_incidents_test';
process.env.COGNITO_REGION = 'us-east-1';
process.env.COGNITO_USER_POOL_ID = 'us-east-1_TESTPOOL';
process.env.COGNITO_APP_CLIENT_ID = 'test-client-id';
process.env.ACCESSIBILITY_POLICY_VERSION = '1';
process.env.TERMS_OF_SERVICE_VERSION = '1';
process.env.PERSONAL_DATA_POLICY_VERSION = '1';
