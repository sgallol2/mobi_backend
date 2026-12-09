import { MigrationInterface, QueryRunner } from 'typeorm';

/**
 * Esquema del contexto Monitoreo del Transporte (diagrama transport_monitoring). Solo las tablas
 * del flujo de ingesta 6.3: vehicle_state y processed_event. Alertas, trip_update y outbox
 * quedan para cuando se implementen.
 *
 * Columnas agregadas al diagrama (por confirmar con el equipo): label, wheelchair_accessible,
 * trip_start_date, trip_start_time y shape_distance_m.
 */
export class InitTransportMonitoring1765300000000 implements MigrationInterface {
  name = 'InitTransportMonitoring1765300000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query('CREATE SCHEMA IF NOT EXISTS transport_monitoring');
    await q.query(`
      CREATE TABLE transport_monitoring.vehicle_state (
        vehicle_key           varchar(128) PRIMARY KEY,
        source_id             varchar(64)  NOT NULL,
        source_vehicle_id     varchar(64)  NOT NULL,
        vehicle_id            varchar(64),
        label                 varchar(64),
        wheelchair_accessible varchar(32)  NOT NULL DEFAULT 'NO_VALUE',
        route_id              varchar(64),
        direction_id          smallint,
        trip_id               varchar(128),
        trip_start_date       varchar(8),
        trip_start_time       varchar(8),
        match_status          varchar(16)  NOT NULL,
        match_confidence      double precision NOT NULL,
        shape_distance_m      double precision,
        lat                   double precision NOT NULL,
        lon                   double precision NOT NULL,
        bearing               double precision,
        speed_mps             double precision,
        occupancy_status      varchar(32),
        event_ts              timestamptz  NOT NULL,
        ingest_ts             timestamptz,
        last_seen_at          timestamptz  NOT NULL,
        freshness_status      varchar(16)  NOT NULL,
        source_mode           varchar(16)  NOT NULL,
        quality_flags         text[]       NOT NULL DEFAULT '{}',
        last_event_id         uuid         NOT NULL,
        gtfs_version          varchar(64),
        updated_at            timestamptz  NOT NULL DEFAULT now(),
        CONSTRAINT chk_vehicle_state_match CHECK (match_status IN ('MATCHED', 'ROUTE_ONLY', 'UNMATCHED')),
        CONSTRAINT chk_vehicle_state_freshness CHECK (freshness_status IN ('FRESH', 'STALE', 'OFFLINE')),
        CONSTRAINT chk_vehicle_state_mode CHECK (source_mode IN ('LIVE', 'REPLAY', 'SIMULATED', 'UNSPECIFIED'))
      )
    `);
    await q.query('CREATE INDEX ix_vehicle_state_route ON transport_monitoring.vehicle_state (route_id)');
    await q.query(`
      CREATE TABLE transport_monitoring.processed_event (
        event_id     uuid PRIMARY KEY,
        topic        varchar(128) NOT NULL,
        processed_at timestamptz  NOT NULL DEFAULT now()
      )
    `);
    // Para purgar por antiguedad (la ventana de deduplicacion no necesita ser infinita).
    await q.query('CREATE INDEX ix_processed_event_at ON transport_monitoring.processed_event (processed_at)');
  }

  public async down(q: QueryRunner): Promise<void> {
    await q.query('DROP TABLE transport_monitoring.processed_event');
    await q.query('DROP TABLE transport_monitoring.vehicle_state');
    await q.query('DROP SCHEMA transport_monitoring');
  }
}
