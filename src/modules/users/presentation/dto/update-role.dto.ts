import { IsEnum } from 'class-validator';
import { Role } from '../../domain/value-objects/role.vo';

export class UpdateRoleDto {
  @IsEnum(Role)
  role: Role;
}
