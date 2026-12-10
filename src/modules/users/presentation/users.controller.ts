import { Body, Controller, Get, Param, ParseUUIDPipe, Patch } from '@nestjs/common';
import { CurrentUser } from '../../auth/presentation/decorators/current-user.decorator';
import { Roles } from '../../auth/presentation/decorators/roles.decorator';
import { ChangeRoleUseCase } from '../application/use-cases/change-role.use-case';
import { UpdateLanguageUseCase } from '../application/use-cases/update-language.use-case';
import { User } from '../domain/entities/user.entity';
import { Role } from '../domain/value-objects/role.vo';
import { UpdateMeDto } from './dto/update-me.dto';
import { UpdateRoleDto } from './dto/update-role.dto';
import { UserResponseDto } from './dto/user-response.dto';

/** Adaptador de entrada HTTP: traduce peticiones a casos de uso. */
@Controller()
export class UsersController {
  constructor(
    private readonly updateLanguage: UpdateLanguageUseCase,
    private readonly changeRole: ChangeRoleUseCase,
  ) {}

  @Get('me')
  me(@CurrentUser() user: User): UserResponseDto {
    return UserResponseDto.from(user);
  }

  /** Solo campos de preferencia. El rol no se puede escribir por aqui (el DTO lo rechaza). */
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
