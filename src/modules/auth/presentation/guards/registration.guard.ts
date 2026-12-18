import { CanActivate, ExecutionContext, ForbiddenException, Injectable } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { needsRegistration, User } from '../../../users/domain/entities/user.entity';
import { ALLOW_UNREGISTERED_KEY } from '../decorators/allow-unregistered.decorator';

/**
 * Una persona ciudadana sin registro completo solo usa las rutas marcadas con @AllowUnregistered
 * (consultar su perfil y registrarse). Corre despues de JwtAuthGuard, que carga request.user.
 */
@Injectable()
export class RegistrationGuard implements CanActivate {
  constructor(private readonly reflector: Reflector) {}

  canActivate(context: ExecutionContext): boolean {
    const allowed = this.reflector.getAllAndOverride<boolean>(ALLOW_UNREGISTERED_KEY, [
      context.getHandler(),
      context.getClass(),
    ]);
    const user: User | undefined = context.switchToHttp().getRequest().user;
    // Sin usuario la ruta es publica (JwtAuthGuard ya rechazo las demas).
    if (allowed || !user || !needsRegistration(user)) return true;
    throw new ForbiddenException({
      statusCode: 403,
      message: 'Completa tu registro: acepta los terminos y la politica de datos',
      code: 'REGISTRATION_INCOMPLETE',
    });
  }
}
