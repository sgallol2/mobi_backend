import { Role } from '../../domain/value-objects/role.vo';
import { User } from '../../domain/entities/user.entity';

/** Lo que la API muestra de un usuario (sin cognitoSub ni rastro interno). */
export class UserResponseDto {
  userId: string;
  role: Role;
  language: string;
  roleUpdatedAt: Date | null;
  createdAt: Date;

  static from(u: User): UserResponseDto {
    return {
      userId: u.userId,
      role: u.role,
      language: u.language,
      roleUpdatedAt: u.roleUpdatedAt,
      createdAt: u.createdAt,
    };
  }
}
