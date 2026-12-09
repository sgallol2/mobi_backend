import { Body, Controller, Delete, Get, HttpCode, Put } from '@nestjs/common';
import { CurrentUser } from '../auth/decorators/current-user.decorator';
import { UserProfile } from '../users/user-profile.entity';
import { AccessibilityService } from './accessibility.service';
import { PutAccessibilityProfileDto } from './dto/put-accessibility-profile.dto';

@Controller('me')
export class AccessibilityController {
  constructor(private readonly service: AccessibilityService) {}

  @Put('accessibility-profile')
  put(@CurrentUser() user: UserProfile, @Body() dto: PutAccessibilityProfileDto) {
    return this.service.put(user, dto);
  }

  @Get('accessibility-profile')
  get(@CurrentUser() user: UserProfile) {
    return this.service.get(user);
  }

  /** Revoca el consentimiento y borra el perfil. Idempotente. */
  @Delete('accessibility-profile')
  @HttpCode(204)
  async revoke(@CurrentUser() user: UserProfile) {
    await this.service.revoke(user);
  }

  @Get('consents')
  consents(@CurrentUser() user: UserProfile) {
    return this.service.listConsents(user);
  }
}
