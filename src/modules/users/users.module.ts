import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { ROLE_CHANGE_TRANSACTION } from './application/ports/role-change-transaction.port';
import { USER_REPOSITORY } from './application/ports/user.repository';
import { ChangeRoleUseCase } from './application/use-cases/change-role.use-case';
import { ProvisionUserUseCase } from './application/use-cases/provision-user.use-case';
import { UpdateLanguageUseCase } from './application/use-cases/update-language.use-case';
import { TypeOrmRoleChangeTransaction } from './infrastructure/adapters/typeorm/typeorm-role-change.transaction';
import { TypeOrmUserRepository } from './infrastructure/adapters/typeorm/typeorm-user.repository';
import { UserProfileOrmEntity } from './infrastructure/adapters/typeorm/user-profile.orm-entity';
import { UsersController } from './presentation/users.controller';

@Module({
  imports: [TypeOrmModule.forFeature([UserProfileOrmEntity])],
  controllers: [UsersController],
  providers: [
    // puerto -> adaptador
    { provide: USER_REPOSITORY, useClass: TypeOrmUserRepository },
    { provide: ROLE_CHANGE_TRANSACTION, useClass: TypeOrmRoleChangeTransaction },
    // casos de uso
    ProvisionUserUseCase,
    UpdateLanguageUseCase,
    ChangeRoleUseCase,
  ],
  exports: [ProvisionUserUseCase],
})
export class UsersModule {}
