import { Column, Entity, PrimaryGeneratedColumn } from 'typeorm';

@Entity({ name: 'consent_record', schema: 'users' })
export class ConsentRecordOrmEntity {
  @PrimaryGeneratedColumn('uuid', { name: 'consent_id' })
  consentId: string;

  @Column({ name: 'user_id', type: 'uuid' })
  userId: string;

  @Column({ type: 'varchar', length: 64 })
  purpose: string;

  @Column({ name: 'policy_version', type: 'int' })
  policyVersion: number;

  @Column({ name: 'granted_at', type: 'timestamptz', default: () => 'now()' })
  grantedAt: Date;

  @Column({ name: 'revoked_at', type: 'timestamptz', nullable: true })
  revokedAt: Date | null;
}
