/**
 * Errores de negocio. El dominio y los casos de uso los lanzan sin saber nada de HTTP;
 * la capa de interfaz los traduce (ver shared/interface/domain-error.filter.ts).
 */
export type DomainErrorKind = 'not_found' | 'forbidden' | 'conflict' | 'unprocessable' | 'unavailable';

export abstract class DomainError extends Error {
  abstract readonly kind: DomainErrorKind;

  /** Campos extra que viajan en la respuesta (p. ej. code, currentPolicyVersion). */
  constructor(
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = new.target.name;
  }
}

export class NotFoundError extends DomainError {
  readonly kind = 'not_found' as const;
}
export class ForbiddenError extends DomainError {
  readonly kind = 'forbidden' as const;
}
export class ConflictError extends DomainError {
  readonly kind = 'conflict' as const;
}
export class UnprocessableError extends DomainError {
  readonly kind = 'unprocessable' as const;
}
/** Un servicio externo del que depende la peticion no responde. */
export class UnavailableError extends DomainError {
  readonly kind = 'unavailable' as const;
}
