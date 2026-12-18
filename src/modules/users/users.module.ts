import { Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { LEGAL_VERSIONS } from './application/legal-versions.token';
import { REGISTRATION_TRANSACTION } from './application/ports/registration-transaction.port';
import { ROLE_CHANGE_TRANSACTION } from './application/ports/role-change-transaction.port';
import { USER_REPOSITORY } from './application/ports/user.repository';
import { ChangeRoleUseCase } from './application/use-cases/change-role.use-case';
import { CompleteRegistrationUseCase } from './application/use-cases/complete-registration.use-case';
import { GetLegalVersionsUseCase } from './application/use-cases/get-legal-versions.use-case';
import { ProvisionUserUseCase } from './application/use-cases/provision-user.use-case';
import { UpdateLanguageUseCase } from './application/use-cases/update-language.use-case';
import { LegalDocument, LegalVersions } from './domain/value-objects/legal-document.vo';
import { LegalAcceptanceOrmEntity } from './infrastructure/adapters/typeorm/legal-acceptance.orm-entity';
import { TypeOrmRegistrationTransaction } from './infrastructure/adapters/typeorm/typeorm-registration.transaction';
import { TypeOrmRoleChangeTransaction } from './infrastructure/adapters/typeorm/typeorm-role-change.transaction';
import { TypeOrmUserRepository } from './infrastructure/adapters/typeorm/typeorm-user.repository';
import { UserProfileOrmEntity } from './infrastructure/adapters/typeorm/user-profile.orm-entity';
import { UsersController } from './presentation/users.controller';

@Module({
  imports: [TypeOrmModule.forFeature([UserProfileOrmEntity, LegalAcceptanceOrmEntity])],
  controllers: [UsersController],
  providers: [
    // puerto -> adaptador
    { provide: USER_REPOSITORY, useClass: TypeOrmUserRepository },
    { provide: ROLE_CHANGE_TRANSACTION, useClass: TypeOrmRoleChangeTransaction },
    { provide: REGISTRATION_TRANSACTION, useClass: TypeOrmRegistrationTransaction },
    {
      provide: LEGAL_VERSIONS,
      inject: [ConfigService],
      useFactory: (config: ConfigService): LegalVersions => ({
        [LegalDocument.TermsOfService]: Number(config.get('TERMS_OF_SERVICE_VERSION') ?? 1),
        [LegalDocument.PersonalDataPolicy]: Number(config.get('PERSONAL_DATA_POLICY_VERSION') ?? 1),
      }),
    },
    // casos de uso
    ProvisionUserUseCase,
    UpdateLanguageUseCase,
    ChangeRoleUseCase,
    CompleteRegistrationUseCase,
    GetLegalVersionsUseCase,
  ],
  exports: [ProvisionUserUseCase],
})
export class UsersModule {}
