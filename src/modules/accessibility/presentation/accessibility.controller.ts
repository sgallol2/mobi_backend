import { Body, Controller, Delete, Get, HttpCode, Put } from '@nestjs/common';
import { CurrentUser } from '../../auth/presentation/decorators/current-user.decorator';
import { User } from '../../users/domain/entities/user.entity';
import { GetAccessibilityProfileUseCase } from '../application/use-cases/get-accessibility-profile.use-case';
import { ListConsentsUseCase } from '../application/use-cases/list-consents.use-case';
import { PutAccessibilityProfileUseCase } from '../application/use-cases/put-accessibility-profile.use-case';
import { RevokeAccessibilityConsentUseCase } from '../application/use-cases/revoke-accessibility-consent.use-case';
import { PutAccessibilityProfileDto } from './dto/put-accessibility-profile.dto';

/** Adaptador de entrada HTTP: traduce peticiones a casos de uso. */
@Controller('me')
export class AccessibilityController {
  constructor(
    private readonly putProfile: PutAccessibilityProfileUseCase,
    private readonly getProfile: GetAccessibilityProfileUseCase,
    private readonly revokeConsent: RevokeAccessibilityConsentUseCase,
    private readonly listConsents: ListConsentsUseCase,
  ) {}

  @Put('accessibility-profile')
  put(@CurrentUser() user: User, @Body() dto: PutAccessibilityProfileDto) {
    const { acceptedPolicyVersion, ...profile } = dto;
    return this.putProfile.execute({
      requester: { userId: user.userId, role: user.role },
      acceptedPolicyVersion,
      profile,
    });
  }

  @Get('accessibility-profile')
  get(@CurrentUser() user: User) {
    return this.getProfile.execute(user.userId);
  }

  /** Revoca el consentimiento y borra el perfil. Idempotente. */
  @Delete('accessibility-profile')
  @HttpCode(204)
  async revoke(@CurrentUser() user: User) {
    await this.revokeConsent.execute(user.userId);
  }

  @Get('consents')
  consents(@CurrentUser() user: User) {
    return this.listConsents.execute(user.userId);
  }
}
