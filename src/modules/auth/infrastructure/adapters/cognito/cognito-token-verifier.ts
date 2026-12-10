import { Inject, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JWTVerifyGetKey, jwtVerify } from 'jose';
import { cognitoIssuer } from '../../../../../config/env.validation';
import { InvalidTokenError, TokenVerifier, VerifiedToken } from '../../../application/ports/token-verifier.port';
import { JWKS_PROVIDER } from './jwks.provider';

/**
 * Adaptador de Cognito. Valida el ACCESS token: firma (JWKS del user pool), issuer,
 * expiracion, token_use=access y client_id. El ID token se rechaza.
 */
@Injectable()
export class CognitoTokenVerifier implements TokenVerifier {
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
    try {
      const { payload } = await jwtVerify(token, this.jwks, {
        issuer: this.issuer,
        algorithms: ['RS256'],
      });
      if (payload.token_use !== 'access') throw new Error('token_use must be access');
      if (payload.client_id !== this.clientId) throw new Error('unexpected client_id');
      if (typeof payload.sub !== 'string' || payload.sub.length === 0) throw new Error('missing sub');
      return { sub: payload.sub };
    } catch (err) {
      throw new InvalidTokenError((err as Error).message);
    }
  }
}
