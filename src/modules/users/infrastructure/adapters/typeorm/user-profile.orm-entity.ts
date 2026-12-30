import { Column, CreateDateColumn, Entity, PrimaryGeneratedColumn, UpdateDateColumn } from 'typeorm';
import { Role } from '../../../domain/value-objects/role.vo';

/** Mapeo de la tabla user_profile. Es un detalle de infraestructura: el dominio usa User. */
@Entity({ name: 'user_profile', schema: 'users' })
export class UserProfileOrmEntity {
  @PrimaryGeneratedColumn('uuid', { name: 'user_id' })
  userId: string;

  @Column({ name: 'cognito_sub', type: 'varchar', length: 128 })
  cognitoSub: string;

  @Column({ type: 'varchar', length: 20, default: Role.Citizen })
  role: Role;

  @Column({ name: 'role_updated_at', type: 'timestamptz', nullable: true })
  roleUpdatedAt: Date | null;

  @Column({ name: 'role_updated_by', type: 'uuid', nullable: true })
  roleUpdatedBy: string | null;

  @Column({ type: 'varchar', length: 10, default: 'es' })
  language: string;

  @Column({ name: 'registered_at', type: 'timestamptz', nullable: true })
  registeredAt: Date | null;

  @CreateDateColumn({ name: 'created_at', type: 'timestamptz' })
  createdAt: Date;

  @UpdateDateColumn({ name: 'updated_at', type: 'timestamptz' })
  updatedAt: Date;
}
