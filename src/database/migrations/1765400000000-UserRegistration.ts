import { MigrationInterface, QueryRunner } from 'typeorm';

/**
 * Registro de la persona ciudadana: aceptacion de terminos y condiciones y de la politica de
 * tratamiento de datos personales (Ley 1581 de 2012).
 * - user_profile.registered_at: NULL mientras la persona no completa el registro.
 * - legal_acceptance: que version de cada documento acepto y cuando (modulo users).
 *   El consentimiento de datos sensibles de accesibilidad sigue en consent_record (modulo accessibility).
 */
export class UserRegistration1765400000000 implements MigrationInterface {
  name = 'UserRegistration1765400000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query('ALTER TABLE user_profile ADD COLUMN registered_at timestamptz');

    await q.query(`
      CREATE TABLE legal_acceptance (
        acceptance_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id       uuid NOT NULL REFERENCES user_profile(user_id) ON DELETE CASCADE,
        document      varchar(64) NOT NULL,
        version       integer NOT NULL,
        accepted_at   timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT chk_legal_acceptance_document
          CHECK (document IN ('terms_of_service', 'personal_data_policy')),
        CONSTRAINT chk_legal_acceptance_version CHECK (version > 0),
        CONSTRAINT uq_legal_acceptance UNIQUE (user_id, document, version)
      )
    `);
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('DROP TABLE legal_acceptance');
    await q.query('ALTER TABLE user_profile DROP COLUMN registered_at');
  }
}
