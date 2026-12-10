import { Injectable } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { AccessibilityQueries } from '../../../application/ports/accessibility-queries.port';
import { AccessibilityProfile } from '../../../domain/entities/accessibility-profile.entity';
import { Consent } from '../../../domain/entities/consent.entity';
import { toConsent, toProfile } from './accessibility.mapper';
import { AccessibilityProfileOrmEntity } from './accessibility-profile.orm-entity';
import { ConsentRecordOrmEntity } from './consent-record.orm-entity';

@Injectable()
export class TypeOrmAccessibilityQueries implements AccessibilityQueries {
  constructor(
    @InjectRepository(AccessibilityProfileOrmEntity)
    private readonly profiles: Repository<AccessibilityProfileOrmEntity>,
    @InjectRepository(ConsentRecordOrmEntity)
    private readonly consents: Repository<ConsentRecordOrmEntity>,
  ) {}

  async findProfile(userId: string): Promise<AccessibilityProfile | null> {
    const e = await this.profiles.findOneBy({ userId });
    return e ? toProfile(e) : null;
  }

  async listConsents(userId: string): Promise<Consent[]> {
    const rows = await this.consents.find({ where: { userId }, order: { grantedAt: 'DESC' } });
    return rows.map(toConsent);
  }
}
