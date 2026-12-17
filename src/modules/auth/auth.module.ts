import { Module } from '@nestjs/common';
import { APP_GUARD } from '@nestjs/core';
import { UsersModule } from '../users/users.module';
import { TOKEN_VERIFIER } from './application/ports/token-verifier.port';
import { AuthenticateUserUseCase } from './application/use-cases/authenticate-user.use-case';
import { CognitoTokenVerifier } from './infrastructure/adapters/cognito/cognito-token-verifier';
import { jwksProvider } from './infrastructure/adapters/cognito/jwks.provider';
import { JwtAuthGuard } from './presentation/guards/jwt-auth.guard';
import { RegistrationGuard } from './presentation/guards/registration.guard';
import { RolesGuard } from './presentation/guards/roles.guard';

@Module({
  imports: [UsersModule],
  providers: [
    jwksProvider,
    // puerto -> adaptador
    { provide: TOKEN_VERIFIER, useClass: CognitoTokenVerifier },
    // casos de uso
    AuthenticateUserUseCase,
    // El orden importa: autenticar, exigir registro completo (citizen) y luego autorizar por rol.
    { provide: APP_GUARD, useClass: JwtAuthGuard },
    { provide: APP_GUARD, useClass: RegistrationGuard },
    { provide: APP_GUARD, useClass: RolesGuard },
  ],
})
export class AuthModule {}
