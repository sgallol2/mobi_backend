import { UnprocessableError } from '../../../../shared/domain/domain-error';
import { LegalDocument, LegalVersions } from '../value-objects/legal-document.vo';

export interface LegalAcceptance {
  readonly userId: string;
  readonly document: LegalDocument;
  readonly version: number;
  readonly acceptedAt: Date;
}

export class LegalVersionMismatchError extends UnprocessableError {
  constructor(current: LegalVersions) {
    super('Hay que aceptar la version vigente de los terminos y de la politica de datos', {
      code: 'LEGAL_VERSION_MISMATCH',
      currentVersions: {
        termsOfService: current[LegalDocument.TermsOfService],
        personalDataPolicy: current[LegalDocument.PersonalDataPolicy],
      },
    });
  }
}

/**
 * Regla: el registro solo se completa si la persona acepto la version VIGENTE de cada documento
 * (si los textos cambiaron mientras llenaba el formulario, debe leer los nuevos).
 * Devuelve las aceptaciones a guardar.
 */
export function buildAcceptances(
  userId: string,
  accepted: LegalVersions,
  current: LegalVersions,
  at: Date,
): LegalAcceptance[] {
  const documents = Object.values(LegalDocument);
  if (documents.some((d) => accepted[d] !== current[d])) throw new LegalVersionMismatchError(current);
  return documents.map((document) => ({ userId, document, version: current[document], acceptedAt: at }));
}
