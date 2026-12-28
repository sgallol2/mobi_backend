// ── External imports ────────────────────────────────────────────────────
import { Inject, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JWTVerifyGetKey, jwtVerify } from 'jose';

// ── Internal imports ────────────────────────────────────────────────────
import { InvalidTokenError, TokenVerifier, VerifiedToken } from '../../../application/ports/token-verifier.port';
import { cognitoIssuer, JWKS_PROVIDER } from './jwks.provider';

/**
 * Cognito adapter. Validates the ACCESS token: signature (user pool JWKS), issuer,
 * expiration, token_use=access and client_id. The ID token is rejected.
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
