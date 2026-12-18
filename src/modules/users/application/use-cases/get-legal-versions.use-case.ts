import { Inject, Injectable } from '@nestjs/common';
import { LegalVersions } from '../../domain/value-objects/legal-document.vo';
import { LEGAL_VERSIONS } from '../legal-versions.token';

/** Versiones vigentes de los documentos legales; la app las necesita ANTES de crear la cuenta. */
@Injectable()
export class GetLegalVersionsUseCase {
  constructor(@Inject(LEGAL_VERSIONS) private readonly current: LegalVersions) {}

  execute(): LegalVersions {
    return this.current;
  }
}
