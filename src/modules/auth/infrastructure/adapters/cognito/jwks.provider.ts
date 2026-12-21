// ── External imports ────────────────────────────────────────────────────
import { Provider } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JWTVerifyGetKey, createRemoteJWKSet } from 'jose';

export const JWKS_PROVIDER = 'JWKS_PROVIDER';

/** Issuer URL of a Cognito user pool (the `iss` claim of its tokens and the base of its JWKS). */
export function cognitoIssuer(region: string, userPoolId: string): string {
  return `https://cognito-idp.${region}.amazonaws.com/${userPoolId}`;
}

/** Public JWKS of the user pool. Tests replace it with a local one. */
export const jwksProvider: Provider = {
  provide: JWKS_PROVIDER,
  inject: [ConfigService],
  useFactory: (config: ConfigService): JWTVerifyGetKey => {
    const issuer = cognitoIssuer(
      config.getOrThrow<string>('COGNITO_REGION'),
      config.getOrThrow<string>('COGNITO_USER_POOL_ID'),
    );

    return createRemoteJWKSet(new URL(`${issuer}/.well-known/jwks.json`));
  },
};
