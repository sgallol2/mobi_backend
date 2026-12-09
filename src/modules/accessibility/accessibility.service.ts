import {
  ForbiddenException,
  Injectable,
  NotFoundException,
  UnprocessableEntityException,
} from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { InjectRepository } from '@nestjs/typeorm';
import { DataSource, IsNull, Repository } from 'typeorm';
import { Role } from '../users/role.enum';
import { UserProfile } from '../users/user-profile.entity';
import { AccessibilityProfile } from './accessibility-profile.entity';
import { ConsentRecord } from './consent-record.entity';
import { ACCESSIBILITY_PURPOSE } from './constants';
import { PutAccessibilityProfileDto } from './dto/put-accessibility-profile.dto';

@Injectable()
export class AccessibilityService {
  private readonly currentPolicyVersion: number;

  constructor(
    private readonly dataSource: DataSource,
    @InjectRepository(AccessibilityProfile) private readonly profiles: Repository<AccessibilityProfile>,
    @InjectRepository(ConsentRecord) private readonly consents: Repository<ConsentRecord>,
    config: ConfigService,
  ) {
    this.currentPolicyVersion = Number(config.get('ACCESSIBILITY_POLICY_VERSION') ?? 1);
  }

  /**
   * Crea o reemplaza el perfil. Regla: no puede existir perfil sin un
   * consentimiento vigente. Si no lo hay, la peticion debe traer la version de
   * politica aceptada y el consentimiento se crea en la misma transaccion.
   */
  async put(user: UserProfile, dto: PutAccessibilityProfileDto): Promise<AccessibilityProfile> {
    return this.dataSource.transaction(async (m) => {
      const role = await this.lockUserAndGetRole(m, user.userId);
      if (role !== Role.Citizen) {
        throw new ForbiddenException('Solo el rol citizen puede declarar un perfil de accesibilidad');
      }

      const active = await m.findOne(ConsentRecord, {
        where: { userId: user.userId, purpose: ACCESSIBILITY_PURPOSE, revokedAt: IsNull() },
      });
      if (!active) {
        if (dto.acceptedPolicyVersion !== this.currentPolicyVersion) {
          throw new UnprocessableEntityException({
            code: 'CONSENT_REQUIRED',
            message: 'Se requiere aceptar la politica vigente para crear el perfil de accesibilidad',
            currentPolicyVersion: this.currentPolicyVersion,
          });
        }
        await m.save(
          m.create(ConsentRecord, {
            userId: user.userId,
            purpose: ACCESSIBILITY_PURPOSE,
            policyVersion: dto.acceptedPolicyVersion,
          }),
        );
      }

      return m.save(
        m.create(AccessibilityProfile, {
          userId: user.userId,
          mobilityMode: dto.mobilityMode,
          stepFreeRequired: dto.stepFreeRequired ?? false,
          maxSlopePct: dto.maxSlopePct ?? null,
          maxWalkM: dto.maxWalkM ?? null,
          transferTimeFactor: dto.transferTimeFactor ?? 1,
          audioGuidance: dto.audioGuidance ?? false,
          highContrast: dto.highContrast ?? false,
        }),
      );
    });
  }

  /** Sin fila = la persona no declaro necesidades (no significa "accesible"). */
  async get(user: UserProfile): Promise<AccessibilityProfile> {
    const profile = await this.profiles.findOneBy({ userId: user.userId });
    if (!profile) throw new NotFoundException('No hay perfil de accesibilidad declarado');
    return profile;
  }

  /** Revocar el consentimiento borra el perfil. El registro de consentimiento se conserva con revoked_at. */
  async revoke(user: UserProfile): Promise<void> {
    await this.dataSource.transaction(async (m) => {
      await this.lockUserAndGetRole(m, user.userId);
      await m.delete(AccessibilityProfile, { userId: user.userId });
      await m.update(
        ConsentRecord,
        { userId: user.userId, purpose: ACCESSIBILITY_PURPOSE, revokedAt: IsNull() },
        { revokedAt: new Date() },
      );
    });
  }

  listConsents(user: UserProfile): Promise<ConsentRecord[]> {
    return this.consents.find({ where: { userId: user.userId }, order: { grantedAt: 'DESC' } });
  }

  /** Serializa las operaciones de consentimiento de un mismo usuario y devuelve su rol actual. */
  private async lockUserAndGetRole(
    m: { query: (sql: string, params?: unknown[]) => Promise<any[]> },
    userId: string,
  ): Promise<string | undefined> {
    const rows = await m.query('SELECT role FROM user_profile WHERE user_id = $1 FOR UPDATE', [userId]);
    return rows[0]?.role;
  }
}
