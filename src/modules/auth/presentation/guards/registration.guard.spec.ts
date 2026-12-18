import { ExecutionContext, ForbiddenException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { Role } from '../../../users/domain/value-objects/role.vo';
import { ALLOW_UNREGISTERED_KEY } from '../decorators/allow-unregistered.decorator';
import { RegistrationGuard } from './registration.guard';

function ctx(user: unknown, allowUnregistered = false) {
  const handler = () => undefined;
  if (allowUnregistered) Reflect.defineMetadata(ALLOW_UNREGISTERED_KEY, true, handler);
  return {
    getHandler: () => handler,
    getClass: () => class {},
    switchToHttp: () => ({ getRequest: () => ({ user }) }),
  } as unknown as ExecutionContext;
}

describe('RegistrationGuard', () => {
  const guard = new RegistrationGuard(new Reflector());
  const pending = { role: Role.Citizen, registeredAt: null };

  it('rechaza a un citizen sin registro completo con el codigo REGISTRATION_INCOMPLETE', () => {
    const err = (() => {
      try {
        return guard.canActivate(ctx(pending));
      } catch (e) {
        return e;
      }
    })();
    expect(err).toBeInstanceOf(ForbiddenException);
    expect((err as ForbiddenException).getResponse()).toMatchObject({ code: 'REGISTRATION_INCOMPLETE' });
  });

  it('deja pasar a un citizen sin registro en las rutas @AllowUnregistered', () => {
    expect(guard.canActivate(ctx(pending, true))).toBe(true);
  });

  it('deja pasar a un citizen registrado', () => {
    expect(guard.canActivate(ctx({ role: Role.Citizen, registeredAt: new Date() }))).toBe(true);
  });

  it.each([Role.Reviewer, Role.Admin])('el personal (%s) no pasa por el registro ciudadano', (role) => {
    expect(guard.canActivate(ctx({ role, registeredAt: null }))).toBe(true);
  });

  it('las rutas publicas (sin usuario) pasan', () => {
    expect(guard.canActivate(ctx(undefined))).toBe(true);
  });
});
