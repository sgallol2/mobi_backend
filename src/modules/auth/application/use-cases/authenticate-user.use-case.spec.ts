import { AuthenticateUserUseCase } from './authenticate-user.use-case';
import { InvalidTokenError } from '../ports/token-verifier.port';

describe('AuthenticateUserUseCase (caso de uso, sin Cognito ni base de datos)', () => {
  const user = { userId: 'u1', cognitoSub: 'sub-1' };
  const verify = jest.fn();
  const provision = jest.fn();
  const useCase = new AuthenticateUserUseCase({ verify } as any, { execute: provision } as any);

  beforeEach(() => {
    verify.mockReset();
    provision.mockReset();
  });

  it('token valido -> aprovisiona/carga el perfil del sub', async () => {
    verify.mockResolvedValue({ sub: 'sub-1' });
    provision.mockResolvedValue(user);
    await expect(useCase.execute('tok')).resolves.toBe(user);
    expect(provision).toHaveBeenCalledWith('sub-1');
  });

  it('token invalido -> propaga InvalidTokenError y no toca el perfil', async () => {
    verify.mockRejectedValue(new InvalidTokenError('expired'));
    await expect(useCase.execute('tok')).rejects.toBeInstanceOf(InvalidTokenError);
    expect(provision).not.toHaveBeenCalled();
  });
});
