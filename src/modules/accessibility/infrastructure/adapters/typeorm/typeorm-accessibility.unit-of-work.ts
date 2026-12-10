import { Injectable } from '@nestjs/common';
import { DataSource, EntityManager, IsNull } from 'typeorm';
import {
  AccessibilityScope,
  AccessibilityUnitOfWork,
} from '../../../application/ports/accessibility-unit-of-work.port';
import { AccessibilityProfile } from '../../../domain/entities/accessibility-profile.entity';
import { Consent, NewConsent } from '../../../domain/entities/consent.entity';
import { toConsent, toProfile } from './accessibility.mapper';
import { AccessibilityProfileOrmEntity } from './accessibility-profile.orm-entity';
import { ConsentRecordOrmEntity } from './consent-record.orm-entity';

/** Espacio de nombres del candado de transaccion de PostgreSQL para operaciones por usuario. */
const PER_USER_LOCK_NAMESPACE = 1001;

class TypeOrmAccessibilityScope implements AccessibilityScope {
  constructor(private readonly m: EntityManager) {}

  async findActiveConsent(userId: string, purpose: string): Promise<Consent | null> {
    const e = await this.m.findOne(ConsentRecordOrmEntity, {
      where: { userId, purpose, revokedAt: IsNull() },
    });
    return e ? toConsent(e) : null;
  }

  async saveConsent(consent: NewConsent): Promise<Consent> {
    return toConsent(await this.m.save(this.m.create(ConsentRecordOrmEntity, consent)));
  }

  async saveProfile(p: AccessibilityProfile): Promise<AccessibilityProfile> {
    const { updatedAt: _ignored, ...columns } = p;
    return toProfile(await this.m.save(this.m.create(AccessibilityProfileOrmEntity, columns)));
  }

  async deleteProfile(userId: string): Promise<void> {
    await this.m.delete(AccessibilityProfileOrmEntity, { userId });
  }

  async revokeActiveConsents(userId: string, purpose: string, at: Date): Promise<void> {
    await this.m.update(
      ConsentRecordOrmEntity,
      { userId, purpose, revokedAt: IsNull() },
      { revokedAt: at },
    );
  }
}

@Injectable()
export class TypeOrmAccessibilityUnitOfWork implements AccessibilityUnitOfWork {
  constructor(private readonly dataSource: DataSource) {}

  /** Candado de transaccion por usuario: serializa peticiones simultaneas de la misma persona. */
  runForUser<T>(userId: string, work: (scope: AccessibilityScope) => Promise<T>): Promise<T> {
    return this.dataSource.transaction(async (m) => {
      await m.query('SELECT pg_advisory_xact_lock($1, hashtext($2))', [PER_USER_LOCK_NAMESPACE, userId]);
      return work(new TypeOrmAccessibilityScope(m));
    });
  }
}
