import { ConfigService } from '@nestjs/config';
import { generateKeyPair } from 'jose';
import { CognitoTokenVerifier } from './cognito-token-verifier';
import {
  TEST_COGNITO,
  TEST_ISSUER,
  TestKeys,
  createTestKeys,
  signToken,
} from '../../../../../../test/helpers/tokens';

const env: Record<string, string> = {
  COGNITO_REGION: TEST_COGNITO.region,
  COGNITO_USER_POOL_ID: TEST_COGNITO.userPoolId,
  COGNITO_APP_CLIENT_ID: TEST_COGNITO.clientId,
};

describe('CognitoTokenVerifier (adaptador de Cognito)', () => {
  let keys: TestKeys;
  let verifier: CognitoTokenVerifier;

  beforeAll(async () => {
    keys = await createTestKeys();
    const config = { getOrThrow: (k: string) => env[k] } as unknown as ConfigService;
    verifier = new CognitoTokenVerifier(config, keys.jwks);
  });

  it('acepta un access token valido y devuelve el sub', async () => {
    const token = await signToken(keys.privateKey, { sub: 'abc-123' });
    await expect(verifier.verify(token)).resolves.toEqual({ sub: 'abc-123' });
  });

  it('rechaza un token vencido', async () => {
    const token = await signToken(keys.privateKey, {
      sub: 'abc',
      exp: Math.floor(Date.now() / 1000) - 60,
    });
    await expect(verifier.verify(token)).rejects.toThrow();
  });

  it('rechaza un ID token (token_use=id)', async () => {
    const token = await signToken(keys.privateKey, { sub: 'abc', tokenUse: 'id' });
    await expect(verifier.verify(token)).rejects.toThrow('token_use');
  });

  it('rechaza un client_id distinto', async () => {
    const token = await signToken(keys.privateKey, { sub: 'abc', clientId: 'otro-cliente' });
    await expect(verifier.verify(token)).rejects.toThrow('client_id');
  });

  it('rechaza un issuer distinto', async () => {
    const token = await signToken(keys.privateKey, {
      sub: 'abc',
      issuer: TEST_ISSUER + '-otro',
    });
    await expect(verifier.verify(token)).rejects.toThrow();
  });

  it('rechaza un token firmado con otra llave', async () => {
    const other = await generateKeyPair('RS256');
    const token = await signToken(other.privateKey, { sub: 'abc' });
    await expect(verifier.verify(token)).rejects.toThrow();
  });

  it('rechaza basura', async () => {
    await expect(verifier.verify('no-es-un-jwt')).rejects.toThrow();
  });
});
