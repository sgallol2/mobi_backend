import { CanActivate, ExecutionContext, Injectable, Logger, UnauthorizedException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { AuthenticateUserUseCase } from '../../application/use-cases/authenticate-user.use-case';
import { InvalidTokenError } from '../../application/ports/token-verifier.port';
import { IS_PUBLIC_KEY } from '../decorators/public.decorator';

/**
 * Guard global (adaptador de entrada): exige un access token valido (salvo rutas @Public)
 * y carga en request.user el perfil de aplicacion.
 */
@Injectable()
export class JwtAuthGuard implements CanActivate {
  private readonly logger = new Logger(JwtAuthGuard.name);

  constructor(
    private readonly reflector: Reflector,
    private readonly authenticate: AuthenticateUserUseCase,
  ) {}

  async canActivate(context: ExecutionContext): Promise<boolean> {
    const isPublic = this.reflector.getAllAndOverride<boolean>(IS_PUBLIC_KEY, [
      context.getHandler(),
      context.getClass(),
    ]);
    if (isPublic) return true;

    const request = context.switchToHttp().getRequest();
    const match = /^Bearer (.+)$/i.exec(request.headers?.authorization ?? '');
    if (!match) throw new UnauthorizedException();

    try {
      request.user = await this.authenticate.execute(match[1]);
    } catch (err) {
      if (!(err instanceof InvalidTokenError)) throw err; // un fallo de base de datos NO es un 401
      // Nunca se registra el token; solo el motivo.
      this.logger.debug(`Token rechazado: ${err.message}`);
      throw new UnauthorizedException();
    }
    return true;
  }
}
