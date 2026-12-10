import { Inject, Injectable } from '@nestjs/common';
import { ProvisionUserUseCase } from '../../../users/application/use-cases/provision-user.use-case';
import { User } from '../../../users/domain/entities/user.entity';
import { TOKEN_VERIFIER, TokenVerifier } from '../ports/token-verifier.port';

/**
 * Token valido -> perfil de aplicacion (creandolo en la primera vez).
 * El rol sale de la base de datos, nunca del token.
 */
@Injectable()
export class AuthenticateUserUseCase {
  constructor(
    @Inject(TOKEN_VERIFIER) private readonly verifier: TokenVerifier,
    private readonly provisionUser: ProvisionUserUseCase,
  ) {}

  /** @throws InvalidTokenError si el token no es valido */
  async execute(token: string): Promise<User> {
    const { sub } = await this.verifier.verify(token);
    return this.provisionUser.execute(sub);
  }
}
