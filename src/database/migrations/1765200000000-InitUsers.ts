import { MigrationInterface, QueryRunner } from 'typeorm';

export class InitUsers1765200000000 implements MigrationInterface {
  name = 'InitUsers1765200000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query(`
      CREATE TABLE user_profile (
        user_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        cognito_sub     varchar(128) NOT NULL,
        role            varchar(20)  NOT NULL DEFAULT 'citizen',
        role_updated_at timestamptz,
        role_updated_by uuid REFERENCES user_profile(user_id) ON DELETE SET NULL,
        language        varchar(10)  NOT NULL DEFAULT 'es',
        created_at      timestamptz  NOT NULL DEFAULT now(),
        updated_at      timestamptz  NOT NULL DEFAULT now(),
        CONSTRAINT uq_user_profile_cognito_sub UNIQUE (cognito_sub),
        CONSTRAINT chk_user_profile_role CHECK (role IN ('citizen', 'reviewer', 'admin'))
      )
    `);

    await q.query(`
      CREATE TABLE consent_record (
        consent_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id        uuid NOT NULL REFERENCES user_profile(user_id),
        purpose        varchar(64) NOT NULL,
        policy_version integer NOT NULL,
        granted_at     timestamptz NOT NULL DEFAULT now(),
        revoked_at     timestamptz
      )
    `);
    // Como maximo un consentimiento vigente por usuario y proposito.
    await q.query(`
      CREATE UNIQUE INDEX uq_consent_active
        ON consent_record (user_id, purpose) WHERE revoked_at IS NULL
    `);

    await q.query(`
      CREATE TABLE accessibility_profile (
        user_id              uuid PRIMARY KEY REFERENCES user_profile(user_id) ON DELETE CASCADE,
        mobility_mode        varchar(32) NOT NULL,
        step_free_required   boolean NOT NULL DEFAULT false,
        max_slope_pct        double precision,
        max_walk_m           integer,
        transfer_time_factor double precision NOT NULL DEFAULT 1.0,
        audio_guidance       boolean NOT NULL DEFAULT false,
        high_contrast        boolean NOT NULL DEFAULT false,
        updated_at           timestamptz NOT NULL DEFAULT now()
      )
    `);
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('DROP TABLE accessibility_profile');
    await q.query('DROP TABLE consent_record');
    await q.query('DROP TABLE user_profile');
  }
}
