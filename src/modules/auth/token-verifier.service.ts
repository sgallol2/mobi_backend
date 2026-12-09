import { Inject, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JWTVerifyGetKey, jwtVerify } from 'jose';
import { cognitoIssuer } from '../../config/env.validation';

export const JWKS_PROVIDER = 'JWKS_PROVIDER';

export interface VerifiedToken {
  sub: string;
}

/**
 * Valida el ACCESS token de Cognito: firma (JWKS del user pool), issuer,
 * expiracion, token_use=access y client_id. El ID token se rechaza.
 */
@Injectable()
export class TokenVerifierService {
  private readonly issuer: string;
  private readonly clientId: string;

  constructor(
    config: ConfigService,
    @Inject(JWKS_PROVIDER) private readonly jwks: JWTVerifyGetKey,
  ) {
    this.issuer = cognitoIssuer(
      config.getOrThrow<string>('COGNITO_REGION'),
      config.getOrThrow<string>('COGNITO_USER_POOL_ID'),
    );
    this.clientId = config.getOrThrow<string>('COGNITO_APP_CLIENT_ID');
  }

  async verify(token: string): Promise<VerifiedToken> {
    const { payload } = await jwtVerify(token, this.jwks, {
      issuer: this.issuer,
      algorithms: ['RS256'],
    });
    if (payload.token_use !== 'access') throw new Error('token_use must be access');
    if (payload.client_id !== this.clientId) throw new Error('unexpected client_id');
    if (typeof payload.sub !== 'string' || payload.sub.length === 0) throw new Error('missing sub');
    return { sub: payload.sub };
  }
}
