import { Column, Entity, PrimaryColumn, UpdateDateColumn } from 'typeorm';

@Entity({ name: 'accessibility_profile', schema: 'users' })
export class AccessibilityProfileOrmEntity {
  @PrimaryColumn({ name: 'user_id', type: 'uuid' })
  userId: string;

  @Column({ name: 'mobility_mode', type: 'varchar', length: 32 })
  mobilityMode: string;

  @Column({ name: 'step_free_required', type: 'boolean', default: false })
  stepFreeRequired: boolean;

  @Column({ name: 'max_slope_pct', type: 'double precision', nullable: true })
  maxSlopePct: number | null;

  @Column({ name: 'max_walk_m', type: 'int', nullable: true })
  maxWalkM: number | null;

  @Column({ name: 'transfer_time_factor', type: 'double precision', default: 1 })
  transferTimeFactor: number;

  @Column({ name: 'audio_guidance', type: 'boolean', default: false })
  audioGuidance: boolean;

  @Column({ name: 'high_contrast', type: 'boolean', default: false })
  highContrast: boolean;

  @UpdateDateColumn({ name: 'updated_at', type: 'timestamptz' })
  updatedAt: Date;
}
