import { Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { APP_GUARD } from '@nestjs/core';
import { createRemoteJWKSet } from 'jose';
import { cognitoIssuer } from '../../config/env.validation';
import { UsersModule } from '../users/users.module';
import { JwtAuthGuard } from './jwt-auth.guard';
import { RolesGuard } from './roles.guard';
import { JWKS_PROVIDER, TokenVerifierService } from './token-verifier.service';

@Module({
  imports: [UsersModule],
  providers: [
    {
      provide: JWKS_PROVIDER,
      inject: [ConfigService],
      useFactory: (config: ConfigService) => {
        const issuer = cognitoIssuer(
          config.getOrThrow<string>('COGNITO_REGION'),
          config.getOrThrow<string>('COGNITO_USER_POOL_ID'),
        );
        return createRemoteJWKSet(new URL(`${issuer}/.well-known/jwks.json`));
      },
    },
    TokenVerifierService,
    // El orden importa: primero autenticar, luego autorizar por rol.
    { provide: APP_GUARD, useClass: JwtAuthGuard },
    { provide: APP_GUARD, useClass: RolesGuard },
  ],
})
export class AuthModule {}
