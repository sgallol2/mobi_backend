export interface VerifiedToken {
  /** Identificador estable de la persona en el proveedor de identidad. */
  sub: string;
}

/** El token no es valido (firma, expiracion, emisor, tipo o cliente incorrectos). */
export class InvalidTokenError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'InvalidTokenError';
  }
}

/** Puerto de salida: verificar un token de acceso. Hoy lo implementa Cognito. */
export interface TokenVerifier {
  /** @throws InvalidTokenError */
  verify(token: string): Promise<VerifiedToken>;
}

export const TOKEN_VERIFIER = Symbol('TOKEN_VERIFIER');
