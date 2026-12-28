import { Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { ACCESSIBILITY_POLICY_VERSION } from './application/policy-version.token';
import { ACCESSIBILITY_QUERIES } from './application/ports/accessibility-queries.port';
import { ACCESSIBILITY_UNIT_OF_WORK } from './application/ports/accessibility-unit-of-work.port';
import { GetAccessibilityPolicyUseCase } from './application/use-cases/get-accessibility-policy.use-case';
import { GetAccessibilityProfileUseCase } from './application/use-cases/get-accessibility-profile.use-case';
import { ListConsentsUseCase } from './application/use-cases/list-consents.use-case';
import { PutAccessibilityProfileUseCase } from './application/use-cases/put-accessibility-profile.use-case';
import { RevokeAccessibilityConsentUseCase } from './application/use-cases/revoke-accessibility-consent.use-case';
import { AccessibilityProfileOrmEntity } from './infrastructure/adapters/typeorm/accessibility-profile.orm-entity';
import { ConsentRecordOrmEntity } from './infrastructure/adapters/typeorm/consent-record.orm-entity';
import { TypeOrmAccessibilityQueries } from './infrastructure/adapters/typeorm/typeorm-accessibility.queries';
import { TypeOrmAccessibilityUnitOfWork } from './infrastructure/adapters/typeorm/typeorm-accessibility.unit-of-work';
import { AccessibilityPolicyController } from './presentation/accessibility-policy.controller';
import { AccessibilityController } from './presentation/accessibility.controller';

@Module({
  imports: [TypeOrmModule.forFeature([AccessibilityProfileOrmEntity, ConsentRecordOrmEntity])],
  controllers: [AccessibilityController, AccessibilityPolicyController],
  providers: [
    // puerto -> adaptador
    { provide: ACCESSIBILITY_UNIT_OF_WORK, useClass: TypeOrmAccessibilityUnitOfWork },
    { provide: ACCESSIBILITY_QUERIES, useClass: TypeOrmAccessibilityQueries },
    {
      provide: ACCESSIBILITY_POLICY_VERSION,
      inject: [ConfigService],
      useFactory: (config: ConfigService) => Number(config.get('ACCESSIBILITY_POLICY_VERSION') ?? 1),
    },
    // casos de uso
    PutAccessibilityProfileUseCase,
    GetAccessibilityProfileUseCase,
    RevokeAccessibilityConsentUseCase,
    ListConsentsUseCase,
    GetAccessibilityPolicyUseCase,
  ],
  exports: [GetAccessibilityProfileUseCase],
})
export class AccessibilityModule {}
