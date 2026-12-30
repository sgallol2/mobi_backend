import { Column, Entity, PrimaryGeneratedColumn } from 'typeorm';
import { LegalDocument } from '../../../domain/value-objects/legal-document.vo';

@Entity({ name: 'legal_acceptance', schema: 'users' })
export class LegalAcceptanceOrmEntity {
  @PrimaryGeneratedColumn('uuid', { name: 'acceptance_id' })
  acceptanceId: string;

  @Column({ name: 'user_id', type: 'uuid' })
  userId: string;

  @Column({ type: 'varchar', length: 64 })
  document: LegalDocument;

  @Column({ type: 'int' })
  version: number;

  @Column({ name: 'accepted_at', type: 'timestamptz', default: () => 'now()' })
  acceptedAt: Date;
}
