import { MigrationInterface, QueryRunner } from 'typeorm';

/**
 * Tablas de preparacion de la carga del GTFS (docs/motor-rutas-gtfs.md, seccion 1.1): una version se carga
 * aqui, se compara con la activa y, si se aprueba, reemplaza sus filas en el esquema network.
 *
 * Copian las columnas y validaciones de network: una migracion que cambie una tabla de network debe
 * cambiar tambien la de network_staging. Las referencias entre tablas las comprueba el paso validar.
 */
export class NetworkStaging1765600000000 implements MigrationInterface {
  name = 'NetworkStaging1765600000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query('CREATE SCHEMA network_staging');
    // Que version de cada feed esta preparada.
    await q.query(`
      CREATE TABLE network_staging.staged_feed (
        feed_id         varchar(32) PRIMARY KEY,
        feed_version_id uuid        NOT NULL REFERENCES network.feed_version (feed_version_id) ON DELETE CASCADE,
        staged_at       timestamptz NOT NULL DEFAULT now()
      )
    `);
    // Con feed_id en la clave, dos feeds preparados pueden repetir un id: el paso comparar lo informa.
    const tables = {
      agency: 'feed_id, agency_id',
      route: 'feed_id, route_id',
      shape: 'feed_id, shape_id',
      stop: 'feed_id, stop_id',
      route_pattern: 'pattern_id',
      route_pattern_stop: 'pattern_id, stop_sequence',
      trip: 'feed_id, trip_id',
    };
    for (const [table, key] of Object.entries(tables)) {
      await q.query(`
        CREATE TABLE network_staging.${table}
          (LIKE network.${table} INCLUDING DEFAULTS INCLUDING CONSTRAINTS INCLUDING GENERATED, PRIMARY KEY (${key}))
      `);
    }
    await q.query(`
      ALTER TABLE network_staging.route_pattern_stop
        ADD FOREIGN KEY (pattern_id) REFERENCES network_staging.route_pattern (pattern_id) ON DELETE CASCADE
    `);
    await q.query('CREATE INDEX ix_staging_route_pattern_feed ON network_staging.route_pattern (feed_id)');
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('DROP SCHEMA network_staging CASCADE');
  }
}
