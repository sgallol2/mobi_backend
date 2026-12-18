import { Body, Controller, Get, HttpCode, Param, ParseUUIDPipe, Patch, Post } from '@nestjs/common';
import { AllowUnregistered } from '../../auth/presentation/decorators/allow-unregistered.decorator';
import { CurrentUser } from '../../auth/presentation/decorators/current-user.decorator';
import { Public } from '../../auth/presentation/decorators/public.decorator';
import { Roles } from '../../auth/presentation/decorators/roles.decorator';
import { ChangeRoleUseCase } from '../application/use-cases/change-role.use-case';
import { CompleteRegistrationUseCase } from '../application/use-cases/complete-registration.use-case';
import { GetLegalVersionsUseCase } from '../application/use-cases/get-legal-versions.use-case';
import { UpdateLanguageUseCase } from '../application/use-cases/update-language.use-case';
import { User } from '../domain/entities/user.entity';
import { LegalDocument } from '../domain/value-objects/legal-document.vo';
import { Role } from '../domain/value-objects/role.vo';
import { CompleteRegistrationDto } from './dto/complete-registration.dto';
import { UpdateMeDto } from './dto/update-me.dto';
import { UpdateRoleDto } from './dto/update-role.dto';
import { UserResponseDto } from './dto/user-response.dto';

/** Adaptador de entrada HTTP: traduce peticiones a casos de uso. */
@Controller()
export class UsersController {
  constructor(
    private readonly updateLanguage: UpdateLanguageUseCase,
    private readonly changeRole: ChangeRoleUseCase,
    private readonly completeRegistration: CompleteRegistrationUseCase,
    private readonly getLegalVersions: GetLegalVersionsUseCase,
  ) {}

  /** Versiones vigentes de terminos y politica de datos. Publico: se consulta antes de crear la cuenta. */
  @Public()
  @Get('legal/documents')
  legalDocuments() {
    const v = this.getLegalVersions.execute();
    return {
      termsOfService: { version: v[LegalDocument.TermsOfService] },
      personalDataPolicy: { version: v[LegalDocument.PersonalDataPolicy] },
    };
  }

  /** Completa el registro (citizen). Idempotente. */
  @AllowUnregistered()
  @Post('me/registration')
  @HttpCode(200)
  async register(@CurrentUser() user: User, @Body() dto: CompleteRegistrationDto): Promise<UserResponseDto> {
    const registered = await this.completeRegistration.execute({
      requester: user,
      accepted: {
        [LegalDocument.TermsOfService]: dto.acceptedTermsVersion,
        [LegalDocument.PersonalDataPolicy]: dto.acceptedDataPolicyVersion,
      },
    });
    return UserResponseDto.from(registered);
  }

  @AllowUnregistered()
  @Get('me')
  me(@CurrentUser() user: User): UserResponseDto {
    return UserResponseDto.from(user);
  }

  /** Solo campos de preferencia. El rol no se puede escribir por aqui (el DTO lo rechaza). */
  @AllowUnregistered()
  @Patch('me')
  async updateMe(@CurrentUser() user: User, @Body() dto: UpdateMeDto): Promise<UserResponseDto> {
    return UserResponseDto.from(dto.language ? await this.updateLanguage.execute(user, dto.language) : user);
  }

  @Roles(Role.Admin)
  @Patch('users/:id/role')
  async changeUserRole(
    @CurrentUser() actor: User,
    @Param('id', ParseUUIDPipe) id: string,
    @Body() dto: UpdateRoleDto,
  ): Promise<UserResponseDto> {
    const user = await this.changeRole.execute({ actorId: actor.userId, targetUserId: id, newRole: dto.role });
    return UserResponseDto.from(user);
  }
}
