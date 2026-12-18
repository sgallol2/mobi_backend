import { Inject, Injectable } from '@nestjs/common';
import { ForbiddenError, NotFoundError } from '../../../../shared/domain/domain-error';
import { buildAcceptances } from '../../domain/entities/legal-acceptance.entity';
import { User } from '../../domain/entities/user.entity';
import { LegalVersions } from '../../domain/value-objects/legal-document.vo';
import { Role } from '../../domain/value-objects/role.vo';
import { LEGAL_VERSIONS } from '../legal-versions.token';
import { REGISTRATION_TRANSACTION, RegistrationTransaction } from '../ports/registration-transaction.port';

/**
 * Completa el registro de una persona ciudadana: guarda la aceptacion de terminos y de la politica
 * de datos y marca registered_at, todo en una transaccion. Idempotente: si ya estaba registrada,
 * devuelve el usuario sin crear nuevas aceptaciones.
 *
 * El perfil de accesibilidad NO es parte de esta operacion: es opcional y se guarda despues con
 * PUT /me/accessibility-profile.
 */
@Injectable()
export class CompleteRegistrationUseCase {
  constructor(
    @Inject(REGISTRATION_TRANSACTION) private readonly tx: RegistrationTransaction,
    @Inject(LEGAL_VERSIONS) private readonly currentVersions: LegalVersions,
  ) {}

  async execute(input: { requester: User; accepted: LegalVersions }): Promise<User> {
    if (input.requester.role !== Role.Citizen) {
      throw new ForbiddenError('El registro es solo para cuentas ciudadanas');
    }
    return this.tx.run(async (scope) => {
      const user = await scope.findByIdForUpdate(input.requester.userId);
      if (!user) throw new NotFoundError('Usuario no encontrado');
      if (user.registeredAt) return user;

      const now = new Date();
      await scope.saveAcceptances(buildAcceptances(user.userId, input.accepted, this.currentVersions, now));
      return scope.markRegistered(user.userId, now);
    });
  }
}
