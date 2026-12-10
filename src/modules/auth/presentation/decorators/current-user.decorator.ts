import { createParamDecorator, ExecutionContext } from '@nestjs/common';
import { User } from '../../../users/domain/entities/user.entity';

/** Perfil de aplicacion de quien hace la peticion (cargado por JwtAuthGuard). */
export const CurrentUser = createParamDecorator((_data: unknown, ctx: ExecutionContext): User => {
  return ctx.switchToHttp().getRequest().user;
});
