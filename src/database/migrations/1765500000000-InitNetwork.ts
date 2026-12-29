import { MigrationInterface, QueryRunner } from 'typeorm';

/**
 * Esquema de Gestion de la Red: lo que necesitan el mapa y monitoring del GTFS estatico (docs/esquemas-datos.md,
 * seccion 1). Las tablas guardan solo la version activa de cada feed; las anteriores quedan en su gtfs.zip.
 *
 * - Sin horarios: stop_times y calendarios los usa OTP desde los zips. De ellos solo queda el orden de las
 *   paradas, en route_pattern_stop.
 * - Los ids van como vienen en el GTFS, sin prefijo. La clave primaria impide que dos feeds repitan uno.
 * - Requiere PostGIS: imagen postgis/postgis en local, extension disponible en RDS.
 */
export class InitNetwork1765500000000 implements MigrationInterface {
  name = 'InitNetwork1765500000000';

  public async up(q: QueryRunner): Promise<void> {
    await q.query('CREATE EXTENSION IF NOT EXISTS postgis');
    await q.query('CREATE SCHEMA network');

    await q.query(`
      CREATE TABLE network.feed_version (
        feed_version_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        feed_id               varchar(32)  NOT NULL,
        version               varchar(64)  NOT NULL,
        source_uri            text         NOT NULL,
        checksum_sha256       char(64)     NOT NULL,
        validation_status     varchar(16)  NOT NULL DEFAULT 'PENDING',
        validation_report_uri text,
        is_active             boolean      NOT NULL DEFAULT false,
        created_at            timestamptz  NOT NULL DEFAULT now(),
        published_at          timestamptz,
        published_by          varchar(128),
        CONSTRAINT uq_feed_version UNIQUE (feed_id, version),
        CONSTRAINT uq_feed_version_checksum UNIQUE (checksum_sha256),
        CONSTRAINT chk_feed_version_checksum CHECK (checksum_sha256 ~ '^[0-9a-f]{64}$'),
        CONSTRAINT chk_feed_version_validation
          CHECK (validation_status IN ('PENDING', 'PASSED', 'WARNINGS', 'FAILED')),
        CONSTRAINT chk_feed_version_active
          CHECK (NOT is_active OR (validation_status IN ('PASSED', 'WARNINGS') AND published_at IS NOT NULL))
      )
    `);
    // Una version activa por feed (metro, alimentadoras, integrados, buses).
    await q.query('CREATE UNIQUE INDEX uq_feed_version_active ON network.feed_version (feed_id) WHERE is_active');

    await q.query(`
      CREATE TABLE network.agency (
        agency_id       varchar(64)  PRIMARY KEY,
        feed_id         varchar(32)  NOT NULL,
        agency_name     varchar(255) NOT NULL,
        agency_url      text         NOT NULL,
        agency_timezone varchar(64)  NOT NULL,
        agency_lang     varchar(16),
        agency_phone    varchar(64)
      )
    `);
    await q.query(`
      CREATE TABLE network.route (
        route_id         varchar(64) PRIMARY KEY,
        feed_id          varchar(32) NOT NULL,
        agency_id        varchar(64) NOT NULL REFERENCES network.agency (agency_id),
        route_short_name varchar(64),
        route_long_name  varchar(255),
        route_desc       text,
        route_type       smallint    NOT NULL,
        route_color      char(6),
        route_text_color char(6),
        route_sort_order integer,
        CONSTRAINT chk_route_name CHECK (route_short_name IS NOT NULL OR route_long_name IS NOT NULL)
      )
    `);
    await q.query(`
      CREATE TABLE network.shape (
        shape_id varchar(64) PRIMARY KEY,
        feed_id  varchar(32) NOT NULL,
        geom     geometry(LineString, 4326) NOT NULL,
        length_m double precision GENERATED ALWAYS AS (ST_Length(geom::geography)) STORED
      )
    `);
    await q.query(`
      CREATE TABLE network.stop (
        stop_id             varchar(64)  PRIMARY KEY,
        feed_id             varchar(32)  NOT NULL,
        stop_code           varchar(64),
        stop_name           varchar(255),
        stop_desc           text,
        stop_lat            double precision NOT NULL,
        stop_lon            double precision NOT NULL,
        geom                geometry(Point, 4326)
          GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(stop_lon, stop_lat), 4326)) STORED,
        location_type       smallint     NOT NULL DEFAULT 0,
        parent_station      varchar(64)  REFERENCES network.stop (stop_id),
        wheelchair_boarding smallint     NOT NULL DEFAULT 0,
        CONSTRAINT chk_stop_position CHECK (stop_lat BETWEEN -90 AND 90 AND stop_lon BETWEEN -180 AND 180),
        CONSTRAINT chk_stop_location_type CHECK (location_type BETWEEN 0 AND 4),
        CONSTRAINT chk_stop_wheelchair CHECK (wheelchair_boarding BETWEEN 0 AND 2)
      )
    `);

    // Los viajes de una ruta con el mismo sentido, trazado y paradas comparten un patron: el mapa lee unos
    // cientos de patrones en vez de recorrer casi 100.000 viajes.
    await q.query(`
      CREATE TABLE network.route_pattern (
        pattern_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        feed_id      varchar(32) NOT NULL,
        route_id     varchar(64) NOT NULL REFERENCES network.route (route_id),
        direction_id smallint,
        shape_id     varchar(64) REFERENCES network.shape (shape_id),
        CONSTRAINT chk_route_pattern_direction CHECK (direction_id IN (0, 1))
      )
    `);
    await q.query(`
      CREATE TABLE network.route_pattern_stop (
        pattern_id    uuid        NOT NULL REFERENCES network.route_pattern (pattern_id) ON DELETE CASCADE,
        stop_sequence integer     NOT NULL,
        stop_id       varchar(64) NOT NULL REFERENCES network.stop (stop_id),
        PRIMARY KEY (pattern_id, stop_sequence)
      )
    `);
    await q.query(`
      CREATE TABLE network.trip (
        trip_id               varchar(128) PRIMARY KEY,
        feed_id               varchar(32)  NOT NULL,
        pattern_id            uuid         NOT NULL REFERENCES network.route_pattern (pattern_id),
        trip_headsign         varchar(255),
        wheelchair_accessible smallint     NOT NULL DEFAULT 0,
        CONSTRAINT chk_trip_wheelchair CHECK (wheelchair_accessible BETWEEN 0 AND 2)
      )
    `);

    // Por feed_id se reemplaza una version; los demas sirven a las lecturas y a borrar sin recorrer tablas.
    for (const table of ['agency', 'route', 'shape', 'stop', 'route_pattern', 'trip']) {
      await q.query(`CREATE INDEX ix_${table}_feed ON network.${table} (feed_id)`);
    }
    await q.query('CREATE INDEX ix_route_agency ON network.route (agency_id)');
    await q.query('CREATE INDEX ix_stop_parent ON network.stop (parent_station) WHERE parent_station IS NOT NULL');
    await q.query('CREATE INDEX ix_route_pattern_route ON network.route_pattern (route_id)');
    await q.query('CREATE INDEX ix_route_pattern_shape ON network.route_pattern (shape_id)');
    await q.query('CREATE INDEX ix_route_pattern_stop_stop ON network.route_pattern_stop (stop_id)');
    await q.query('CREATE INDEX ix_trip_pattern ON network.trip (pattern_id)');
  }

  /** No quita PostGIS: puede existir desde antes o usarla otro esquema. */
  public async down(q: QueryRunner): Promise<void> {
    for (const table of [
      'trip', 'route_pattern_stop', 'route_pattern', 'stop', 'shape', 'route', 'agency', 'feed_version',
    ]) {
      await q.query(`DROP TABLE network.${table}`);
    }
    await q.query('DROP SCHEMA network');
  }
}
