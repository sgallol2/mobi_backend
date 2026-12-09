import { ConflictException, ForbiddenException, Injectable, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { DataSource, Repository } from 'typeorm';
import { Role } from './role.enum';
import { UserProfile } from './user-profile.entity';

/** Candado de transaccion que serializa los cambios de rol (son raros). */
const ROLE_CHANGE_LOCK_KEY = 7001;

@Injectable()
export class UsersService {
  constructor(
    @InjectRepository(UserProfile) private readonly repo: Repository<UserProfile>,
    private readonly dataSource: DataSource,
  ) {}

  /**
   * Aprovisionamiento perezoso: la primera peticion autenticada con un sub
   * desconocido crea el perfil con rol citizen. El INSERT ... ON CONFLICT DO
   * NOTHING hace seguras las peticiones simultaneas del mismo sub.
   */
  async findOrCreateBySub(cognitoSub: string): Promise<UserProfile> {
    const existing = await this.repo.findOneBy({ cognitoSub });
    if (existing) return existing;
    await this.repo
      .createQueryBuilder()
      .insert()
      .into(UserProfile)
      .values({ cognitoSub })
      .orIgnore()
      .execute();
    return this.repo.findOneByOrFail({ cognitoSub });
  }

  async updateLanguage(user: UserProfile, language: string): Promise<UserProfile> {
    user.language = language;
    return this.repo.save(user);
  }

  /**
   * Cambia el rol de un usuario. Reglas: nunca se puede dejar el sistema sin
   * administradores, y queda rastro de quien lo cambio y cuando.
   */
  async changeRole(actor: UserProfile, targetUserId: string, newRole: Role): Promise<UserProfile> {
    return this.dataSource.transaction(async (m) => {
      await m.query('SELECT pg_advisory_xact_lock($1)', [ROLE_CHANGE_LOCK_KEY]);

      // El guard ya valido al actor, pero pudo perder el rol antes de entrar aqui.
      const currentActor = await m.findOneBy(UserProfile, { userId: actor.userId });
      if (!currentActor || currentActor.role !== Role.Admin) throw new ForbiddenException();

      const target = await m.findOne(UserProfile, {
        where: { userId: targetUserId },
        lock: { mode: 'pessimistic_write' },
      });
      if (!target) throw new NotFoundException('Usuario no encontrado');
      if (target.role === newRole) return target;

      if (target.role === Role.Admin && newRole !== Role.Admin) {
        const admins = await m.count(UserProfile, { where: { role: Role.Admin } });
        if (admins <= 1) {
          throw new ConflictException('No se puede quitar el rol al ultimo administrador');
        }
      }

      target.role = newRole;
      target.roleUpdatedAt = new Date();
      target.roleUpdatedBy = actor.userId;
      return m.save(target);
    });
  }
}
