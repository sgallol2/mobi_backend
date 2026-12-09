import { Body, Controller, Get, Param, ParseUUIDPipe, Patch } from '@nestjs/common';
import { CurrentUser } from '../auth/decorators/current-user.decorator';
import { Roles } from '../auth/decorators/roles.decorator';
import { UpdateMeDto } from './dto/update-me.dto';
import { UpdateRoleDto } from './dto/update-role.dto';
import { Role } from './role.enum';
import { UserProfile } from './user-profile.entity';
import { UsersService } from './users.service';

function toDto(u: UserProfile) {
  return {
    userId: u.userId,
    role: u.role,
    language: u.language,
    roleUpdatedAt: u.roleUpdatedAt,
    createdAt: u.createdAt,
  };
}

@Controller()
export class UsersController {
  constructor(private readonly users: UsersService) {}

  @Get('me')
  me(@CurrentUser() user: UserProfile) {
    return toDto(user);
  }

  /** Solo campos de preferencia. El rol no se puede escribir por aqui (el DTO lo rechaza). */
  @Patch('me')
  async updateMe(@CurrentUser() user: UserProfile, @Body() dto: UpdateMeDto) {
    if (dto.language) await this.users.updateLanguage(user, dto.language);
    return toDto(user);
  }

  @Roles(Role.Admin)
  @Patch('users/:id/role')
  async changeRole(
    @CurrentUser() actor: UserProfile,
    @Param('id', ParseUUIDPipe) id: string,
    @Body() dto: UpdateRoleDto,
  ) {
    return toDto(await this.users.changeRole(actor, id, dto.role));
  }
}
