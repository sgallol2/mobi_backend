import { User } from '../../../domain/entities/user.entity';
import { UserProfileOrmEntity } from './user-profile.orm-entity';

export function toUser(e: UserProfileOrmEntity): User {
  return {
    userId: e.userId,
    cognitoSub: e.cognitoSub,
    role: e.role,
    language: e.language,
    roleUpdatedAt: e.roleUpdatedAt,
    roleUpdatedBy: e.roleUpdatedBy,
    createdAt: e.createdAt,
  };
}
