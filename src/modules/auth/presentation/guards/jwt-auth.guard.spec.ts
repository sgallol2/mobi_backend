import { ExecutionContext, UnauthorizedException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { InvalidTokenError } from '../../application/ports/token-verifier.port';
import { IS_PUBLIC_KEY } from '../decorators/public.decorator';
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
  const execute = jest.fn();
  const guard = new JwtAuthGuard(new Reflector(), { execute } as any);

  beforeEach(() => execute.mockReset());

  it('deja pasar rutas publicas sin token', async () => {
    const { context } = ctx({}, true);
    await expect(guard.canActivate(context)).resolves.toBe(true);
    expect(execute).not.toHaveBeenCalled();
  });

  it('rechaza si falta el header Authorization', async () => {
    const { context } = ctx({});
    await expect(guard.canActivate(context)).rejects.toThrow(UnauthorizedException);
    expect(execute).not.toHaveBeenCalled();
  });

  it('un token invalido responde 401', async () => {
    execute.mockRejectedValue(new InvalidTokenError('bad'));
    const { context } = ctx({ authorization: 'Bearer xxx' });
    await expect(guard.canActivate(context)).rejects.toThrow(UnauthorizedException);
  });

  it('un fallo que no es del token (p. ej. la base de datos) NO se disfraza de 401', async () => {
    execute.mockRejectedValue(new Error('db down'));
    const { context } = ctx({ authorization: 'Bearer good' });
    const err = await guard.canActivate(context).catch((e) => e);
    expect(err).toBeInstanceOf(Error);
    expect(err).not.toBeInstanceOf(UnauthorizedException);
  });

  it('con token valido carga el perfil en request.user', async () => {
    execute.mockResolvedValue(user);
    const { context, request } = ctx({ authorization: 'Bearer good' });
    await expect(guard.canActivate(context)).resolves.toBe(true);
    expect(execute).toHaveBeenCalledWith('good');
    expect(request.user).toBe(user);
  });
});
