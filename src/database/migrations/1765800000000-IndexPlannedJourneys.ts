import { MigrationInterface, QueryRunner } from 'typeorm';

/** Indice de los viajes sin iniciar, por la fecha desde la que cuenta su expiracion. */
export class IndexPlannedJourneys1765800000000 implements MigrationInterface {
  name = 'IndexPlannedJourneys1765800000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query(`
      CREATE INDEX ix_journey_planned_due ON journeys.journey (GREATEST(created_at, requested_time))
      WHERE status = 'PLANNED'
    `);
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('DROP INDEX journeys.ix_journey_planned_due');
  }
}
