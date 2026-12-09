import { ExecutionContext, UnauthorizedException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { IS_PUBLIC_KEY } from './decorators/public.decorator';
import { JwtAuthGuard } from './jwt-auth.guard';

function ctx(headers: Record<string, string>, isPublic = false) {
  const request: Record<string, any> = { headers };
  const handler = () => undefined;
  if (isPublic) Reflect.defineMetadata(IS_PUBLIC_KEY, true, handler);
  const context = {
    getHandler: () => handler,
    getClass: () => class {},
    switchToHttp: () => ({ getRequest: () => request }),
  } as unknown as ExecutionContext;
  return { context, request };
}

describe('JwtAuthGuard', () => {
  const user = { userId: 'u1', role: 'citizen' };
  const verify = jest.fn();
  const findOrCreateBySub = jest.fn();
  const guard = new JwtAuthGuard(
    new Reflector(),
    { verify } as any,
    { findOrCreateBySub } as any,
  );

  beforeEach(() => {
    verify.mockReset();
    findOrCreateBySub.mockReset();
  });

  it('deja pasar rutas publicas sin token', async () => {
    const { context } = ctx({}, true);
    await expect(guard.canActivate(context)).resolves.toBe(true);
    expect(verify).not.toHaveBeenCalled();
  });

  it('rechaza si falta el header Authorization', async () => {
    const { context } = ctx({});
    await expect(guard.canActivate(context)).rejects.toThrow(UnauthorizedException);
  });

  it('rechaza un token invalido sin tocar la base de datos', async () => {
    verify.mockRejectedValue(new Error('bad'));
    const { context } = ctx({ authorization: 'Bearer xxx' });
    await expect(guard.canActivate(context)).rejects.toThrow(UnauthorizedException);
    expect(findOrCreateBySub).not.toHaveBeenCalled();
  });

  it('con token valido carga el perfil en request.user', async () => {
    verify.mockResolvedValue({ sub: 'sub-1' });
    findOrCreateBySub.mockResolvedValue(user);
    const { context, request } = ctx({ authorization: 'Bearer good' });
    await expect(guard.canActivate(context)).resolves.toBe(true);
    expect(findOrCreateBySub).toHaveBeenCalledWith('sub-1');
    expect(request.user).toBe(user);
  });
});
