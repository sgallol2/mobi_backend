import { MigrationInterface, QueryRunner } from 'typeorm';

/**
 * Esquema de Viajes, primera etapa (docs/esquemas-datos.md, seccion 4): el viaje planificado, la copia de las
 * restricciones con que se planifico y las alternativas, cada una con su detalle completo en `detail`.
 * Los tramos, el progreso y los eventos llegan con el viaje activo.
 *
 * user_id es una referencia logica a users (sin clave foranea entre modulos). El origen y el destino admiten
 * nulo para poder borrarlos cuando un viaje no iniciado expire.
 */
export class InitJourneys1765700000000 implements MigrationInterface {
  name = 'InitJourneys1765700000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query('CREATE EXTENSION IF NOT EXISTS postgis');
    await q.query('CREATE SCHEMA journeys');

    await q.query(`
      CREATE TABLE journeys.journey (
        journey_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id           uuid        NOT NULL,
        status            varchar(16) NOT NULL DEFAULT 'PLANNED',
        origin_geom       geometry(Point, 4326),
        origin_label      varchar(255),
        destination_geom  geometry(Point, 4326),
        destination_label varchar(255),
        requested_time    timestamptz NOT NULL,
        time_mode         varchar(16) NOT NULL DEFAULT 'DEPART_AT',
        engine_id         varchar(16) NOT NULL,
        gtfs_versions     jsonb       NOT NULL,
        created_at        timestamptz NOT NULL DEFAULT now(),
        started_at        timestamptz,
        ended_at          timestamptz,
        updated_at        timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT chk_journey_status
          CHECK (status IN ('PLANNED', 'ACTIVE', 'PAUSED', 'COMPLETED', 'CANCELLED', 'EXPIRED')),
        CONSTRAINT chk_journey_time_mode CHECK (time_mode IN ('DEPART_AT', 'ARRIVE_BY'))
      )
    `);
    await q.query('CREATE INDEX ix_journey_user ON journeys.journey (user_id, created_at DESC)');

    await q.query(`
      CREATE TABLE journeys.journey_constraint_snapshot (
        journey_id           uuid PRIMARY KEY REFERENCES journeys.journey (journey_id) ON DELETE CASCADE,
        profile_applied      boolean NOT NULL,
        step_free_required   boolean NOT NULL,
        max_slope_pct        double precision,
        max_walk_m           integer,
        transfer_time_factor double precision,
        created_at           timestamptz NOT NULL DEFAULT now()
      )
    `);

    await q.query(`
      CREATE TABLE journeys.itinerary (
        itinerary_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        journey_id      uuid        NOT NULL REFERENCES journeys.journey (journey_id) ON DELETE CASCADE,
        rank            smallint    NOT NULL,
        is_selected     boolean     NOT NULL DEFAULT false,
        planned_start   timestamptz NOT NULL,
        planned_end     timestamptz NOT NULL,
        duration_s      integer     NOT NULL,
        walk_distance_m integer     NOT NULL,
        transfers       smallint    NOT NULL,
        detail          jsonb,
        detail_version  smallint    NOT NULL,
        created_at      timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_itinerary_rank UNIQUE (journey_id, rank)
      )
    `);
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('DROP TABLE journeys.itinerary');
    await q.query('DROP TABLE journeys.journey_constraint_snapshot');
    await q.query('DROP TABLE journeys.journey');
    await q.query('DROP SCHEMA journeys');
  }
}
