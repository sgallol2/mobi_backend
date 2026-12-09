import { SignJWT, createLocalJWKSet, exportJWK, generateKeyPair } from 'jose';
import type { JWTVerifyGetKey, KeyLike } from 'jose';

export const TEST_COGNITO = {
  region: 'us-east-1',
  userPoolId: 'us-east-1_TESTPOOL',
  clientId: 'test-client-id',
};
export const TEST_ISSUER = `https://cognito-idp.${TEST_COGNITO.region}.amazonaws.com/${TEST_COGNITO.userPoolId}`;

export interface TestKeys {
  privateKey: KeyLike;
  jwks: JWTVerifyGetKey;
}

/** Par de llaves local con su JWKS: permite firmar tokens "de Cognito" sin red. */
export async function createTestKeys(kid = 'test-key'): Promise<TestKeys> {
  const { publicKey, privateKey } = await generateKeyPair('RS256');
  const jwk = await exportJWK(publicKey);
  jwk.kid = kid;
  jwk.alg = 'RS256';
  jwk.use = 'sig';
  return { privateKey, jwks: createLocalJWKSet({ keys: [jwk] }) };
}

export interface SignOptions {
  sub: string;
  tokenUse?: string;
  clientId?: string;
  issuer?: string;
  /** Epoch en segundos; por defecto, dentro de una hora. */
  exp?: number;
  extraClaims?: Record<string, unknown>;
  kid?: string;
}

export async function signToken(privateKey: KeyLike, o: SignOptions): Promise<string> {
  const now = Math.floor(Date.now() / 1000);
  return new SignJWT({
    token_use: o.tokenUse ?? 'access',
    client_id: o.clientId ?? TEST_COGNITO.clientId,
    ...(o.extraClaims ?? {}),
  })
    .setProtectedHeader({ alg: 'RS256', kid: o.kid ?? 'test-key' })
    .setSubject(o.sub)
    .setIssuer(o.issuer ?? TEST_ISSUER)
    .setIssuedAt(now - 120)
    .setExpirationTime(o.exp ?? now + 3600)
    .sign(privateKey);
}
