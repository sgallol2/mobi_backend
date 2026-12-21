import { parseAppRole, runsBackground, servesHttp } from './app-role.config';
import { validateEnv } from './env.validation';

describe('APP_ROLE', () => {
  it.each([undefined, null, '', '  '])('sin valor (%p) el rol es all', (value) => {
    expect(parseAppRole(value)).toBe('all');
  });

  it.each([
    ['all', 'all'],
    ['api', 'api'],
    [' Worker ', 'worker'],
  ])('acepta %p', (value, expected) => {
    expect(parseAppRole(value)).toBe(expected);
  });

  it('rechaza un rol desconocido', () => {
    expect(() => parseAppRole('consumer')).toThrow(/APP_ROLE debe ser uno de: all, api, worker/);
  });

  it('all hace todo; api solo HTTP; worker solo segundo plano', () => {
    expect([servesHttp('all'), runsBackground('all')]).toEqual([true, true]);
    expect([servesHttp('api'), runsBackground('api')]).toEqual([true, false]);
    expect([servesHttp('worker'), runsBackground('worker')]).toEqual([false, true]);
  });

  it('la validacion del entorno rechaza un APP_ROLE invalido al arrancar', () => {
    const base = {
      DATABASE_URL: 'postgres://x',
      COGNITO_REGION: 'us-east-1',
      COGNITO_USER_POOL_ID: 'pool',
      COGNITO_APP_CLIENT_ID: 'client',
    };
    expect(() => validateEnv({ ...base, APP_ROLE: 'api' })).not.toThrow();
    expect(() => validateEnv({ ...base, APP_ROLE: 'todo' })).toThrow(/APP_ROLE/);
  });
});
