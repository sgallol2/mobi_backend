import { Column, CreateDateColumn, Entity, PrimaryGeneratedColumn, UpdateDateColumn } from 'typeorm';
import { Role } from './role.enum';

@Entity('user_profile')
export class UserProfile {
  @PrimaryGeneratedColumn('uuid', { name: 'user_id' })
  userId: string;

  /** Identificador estable e inmutable del usuario en Cognito. */
  @Column({ name: 'cognito_sub', type: 'varchar', length: 128 })
  cognitoSub: string;

  @Column({ type: 'varchar', length: 20, default: Role.Citizen })
  role: Role;

  @Column({ name: 'role_updated_at', type: 'timestamptz', nullable: true })
  roleUpdatedAt: Date | null;

  /** user_id interno de quien cambio el rol; null si lo asigno el script de arranque. */
  @Column({ name: 'role_updated_by', type: 'uuid', nullable: true })
  roleUpdatedBy: string | null;

  @Column({ type: 'varchar', length: 10, default: 'es' })
  language: string;

  @CreateDateColumn({ name: 'created_at', type: 'timestamptz' })
  createdAt: Date;

  @UpdateDateColumn({ name: 'updated_at', type: 'timestamptz' })
  updatedAt: Date;
}
