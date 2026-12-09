import { createParamDecorator, ExecutionContext } from '@nestjs/common';
import { UserProfile } from '../../users/user-profile.entity';

/** Perfil de aplicacion de quien hace la peticion (cargado por JwtAuthGuard). */
export const CurrentUser = createParamDecorator((_data: unknown, ctx: ExecutionContext): UserProfile => {
  return ctx.switchToHttp().getRequest().user;
});
