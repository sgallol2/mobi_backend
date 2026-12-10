import { Provider } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createRemoteJWKSet } from 'jose';
import { cognitoIssuer } from '../../../../../config/env.validation';

export const JWKS_PROVIDER = 'JWKS_PROVIDER';

/** JWKS publico del user pool. Las pruebas lo reemplazan por uno local. */
export const jwksProvider: Provider = {
  provide: JWKS_PROVIDER,
  inject: [ConfigService],
  useFactory: (config: ConfigService) => {
    const issuer = cognitoIssuer(
      config.getOrThrow<string>('COGNITO_REGION'),
      config.getOrThrow<string>('COGNITO_USER_POOL_ID'),
    );
    return createRemoteJWKSet(new URL(`${issuer}/.well-known/jwks.json`));
  },
};
