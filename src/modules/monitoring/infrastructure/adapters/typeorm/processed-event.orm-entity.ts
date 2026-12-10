import { Column, Entity, PrimaryColumn } from 'typeorm';
import { MONITORING_SCHEMA } from './vehicle-state.orm-entity';

/** Idempotencia: event_id ya aplicados (reentregas de Kafka o reintentos de la ingesta). */
@Entity({ name: 'processed_event', schema: MONITORING_SCHEMA })
export class ProcessedEventOrmEntity {
  @PrimaryColumn({ name: 'event_id', type: 'uuid' })
  eventId: string;

  @Column({ type: 'varchar', length: 128 })
  topic: string;

  @Column({ name: 'processed_at', type: 'timestamptz' })
  processedAt: Date;
}

