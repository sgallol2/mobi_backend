import { MigrationInterface, QueryRunner } from 'typeorm';

/**
 * Nombre del esquema = nombre del modulo (docs/esquemas-datos.md):
 * - Las tablas de usuarios y accesibilidad pasan de public a users (el modulo accessibility esta
 *   por fusionarse en users).
 * - transport_monitoring pasa a llamarse monitoring.
 * Mover o renombrar conserva datos, indices y restricciones.
 */
export class ModuleSchemas1765900000000 implements MigrationInterface {
  name = 'ModuleSchemas1765900000000';

  private readonly userTables = ['user_profile', 'consent_record', 'accessibility_profile', 'legal_acceptance'];

  public async up(q: QueryRunner): Promise<void> {
    await q.query('CREATE SCHEMA users');
    for (const table of this.userTables) await q.query(`ALTER TABLE public.${table} SET SCHEMA users`);
    await q.query('ALTER SCHEMA transport_monitoring RENAME TO monitoring');
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('ALTER SCHEMA monitoring RENAME TO transport_monitoring');
    for (const table of this.userTables) await q.query(`ALTER TABLE users.${table} SET SCHEMA public`);
    await q.query('DROP SCHEMA users');
  }
}
