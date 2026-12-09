import { CanActivate, ExecutionContext, Injectable, Logger, UnauthorizedException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { UsersService } from '../users/users.service';
import { IS_PUBLIC_KEY } from './decorators/public.decorator';
import { TokenVerifierService } from './token-verifier.service';

/**
 * Guard global: exige un access token valido (salvo rutas @Public) y carga en
 * request.user el perfil de aplicacion, creandolo si es la primera vez.
 */
@Injectable()
export class JwtAuthGuard implements CanActivate {
  private readonly logger = new Logger(JwtAuthGuard.name);

  constructor(
    private readonly reflector: Reflector,
    private readonly verifier: TokenVerifierService,
    private readonly users: UsersService,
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

    let sub: string;
    try {
      ({ sub } = await this.verifier.verify(match[1]));
    } catch (err) {
      // Nunca se registra el token; solo el motivo.
      this.logger.debug(`Token rechazado: ${(err as Error).message}`);
      throw new UnauthorizedException();
    }

    request.user = await this.users.findOrCreateBySub(sub);
    return true;
  }
}
