import { ExecutionContext, ForbiddenException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { Role } from '../../../users/domain/value-objects/role.vo';
import { Roles } from '../decorators/roles.decorator';
import { RolesGuard } from './roles.guard';

class Sample {
  @Roles(Role.Admin)
  adminOnly() {}

  @Roles(Role.Admin, Role.Reviewer)
  staff() {}

  open() {}
}

function ctx(handler: () => void, user?: { role: Role }): ExecutionContext {
  return {
    getHandler: () => handler,
    getClass: () => Sample,
    switchToHttp: () => ({ getRequest: () => ({ user }) }),
  } as unknown as ExecutionContext;
}

describe('RolesGuard', () => {
  const guard = new RolesGuard(new Reflector());
  const proto = Sample.prototype;

  it('permite cualquier usuario autenticado si la ruta no pide rol', () => {
    expect(guard.canActivate(ctx(proto.open, { role: Role.Citizen }))).toBe(true);
  });

  it('permite el rol requerido', () => {
    expect(guard.canActivate(ctx(proto.adminOnly, { role: Role.Admin }))).toBe(true);
    expect(guard.canActivate(ctx(proto.staff, { role: Role.Reviewer }))).toBe(true);
  });

  it('rechaza un rol que no corresponde', () => {
    expect(() => guard.canActivate(ctx(proto.adminOnly, { role: Role.Citizen }))).toThrow(ForbiddenException);
    expect(() => guard.canActivate(ctx(proto.adminOnly, { role: Role.Reviewer }))).toThrow(ForbiddenException);
  });

  it('rechaza si no hay usuario cargado', () => {
    expect(() => guard.canActivate(ctx(proto.adminOnly))).toThrow(ForbiddenException);
  });
});
