import { randomUUID } from 'crypto';
import { Injectable } from '@nestjs/common';
import { InjectDataSource } from '@nestjs/typeorm';
import { DataSource, EntityManager } from 'typeorm';
import { ConflictError, UnavailableError } from '../../../../../shared/domain/domain-error';
import type { FeedVersionRepository, NewFeedVersion } from '../../../application/ports/feed-version.repository';
import type { FeedVersion, ValidationStatus } from '../../../domain/entities/feed-version.entity';
import type { NetworkFeed } from '../../../domain/entities/network-feed.entity';
import type { FeedSnapshot } from '../../../domain/services/feed-diff';

const SELECT_VERSION = `
  SELECT feed_version_id AS "feedVersionId", feed_id AS "feedId", version, source_uri AS "sourceUri",
         checksum_sha256 AS checksum, validation_status AS "validationStatus", is_active AS "isActive",
         published_at AS "publishedAt", published_by AS "publishedBy"
    FROM network.feed_version`;

/** Columnas que se copian de network_staging a network, en orden de dependencia. Sin las generadas. */
const TABLES: [table: string, columns: string][] = [
  ['agency', 'agency_id, feed_id, agency_name, agency_url, agency_timezone, agency_lang, agency_phone'],
  ['route', `route_id, feed_id, agency_id, route_short_name, route_long_name, route_desc, route_type,
    route_color, route_text_color, route_sort_order`],
  ['shape', 'shape_id, feed_id, geom'],
  ['stop', `stop_id, feed_id, stop_code, stop_name, stop_desc, stop_lat, stop_lon, location_type,
    parent_station, wheelchair_boarding`],
  ['route_pattern', 'pattern_id, feed_id, route_id, direction_id, shape_id'],
  ['trip', 'trip_id, feed_id, pattern_id, trip_headsign, wheelchair_accessible'],
];

@Injectable()
export class PostgresFeedVersionRepository implements FeedVersionRepository {
  constructor(@InjectDataSource() private readonly ds: DataSource) {}

  async find(feedId: string, version: string): Promise<FeedVersion | null> {
    return (await this.ds.query(`${SELECT_VERSION} WHERE feed_id = $1 AND version = $2`, [feedId, version]))[0] ?? null;
  }

  async findByChecksum(checksum: string): Promise<FeedVersion | null> {
    return (await this.ds.query(`${SELECT_VERSION} WHERE checksum_sha256 = $1`, [checksum]))[0] ?? null;
  }

  list(feedId?: string): Promise<FeedVersion[]> {
    return this.ds.query(`${SELECT_VERSION} WHERE $1::text IS NULL OR feed_id = $1 ORDER BY feed_id, created_at`, [
      feedId ?? null,
    ]);
  }

  async add(v: NewFeedVersion): Promise<FeedVersion> {
    await this.ds.query(
      'INSERT INTO network.feed_version (feed_id, version, source_uri, checksum_sha256) VALUES ($1, $2, $3, $4)',
      [v.feedId, v.version, v.sourceUri, v.checksum],
    );
    return (await this.find(v.feedId, v.version))!;
  }

  async setSource(feedVersionId: string, sourceUri: string): Promise<void> {
    await this.ds.query('UPDATE network.feed_version SET source_uri = $2 WHERE feed_version_id = $1', [
      feedVersionId, sourceUri,
    ]);
  }

  async setValidation(feedVersionId: string, status: ValidationStatus): Promise<void> {
    await this.ds.query('UPDATE network.feed_version SET validation_status = $2 WHERE feed_version_id = $1', [
      feedVersionId, status,
    ]);
  }

  stage(version: FeedVersion, feed: NetworkFeed): Promise<void> {
    const { feedId } = version;
    return this.exclusive(async (m) => {
      await this.clearStaging(m, feedId);
      await insert(m, 'agency', { agency_id: 'text', feed_id: 'text', agency_name: 'text', agency_url: 'text', agency_timezone: 'text', agency_lang: 'text', agency_phone: 'text' },
        feed.agencies.map((a) => [a.agencyId, feedId, a.name, a.url, a.timezone, a.lang, a.phone]));
      await insert(m, 'route', { route_id: 'text', feed_id: 'text', agency_id: 'text', route_short_name: 'text', route_long_name: 'text', route_desc: 'text', route_type: 'int', route_color: 'text', route_text_color: 'text', route_sort_order: 'int' },
        feed.routes.map((r) => [r.routeId, feedId, r.agencyId, r.shortName, r.longName, r.desc, r.type, r.color, r.textColor, r.sortOrder]));
      await insert(m, 'shape', { shape_id: 'text', feed_id: 'text', geom: 'text' },
        feed.shapes.map((s) => [s.shapeId, feedId, `SRID=4326;LINESTRING(${s.points.map(([lat, lon]) => `${lon} ${lat}`).join(',')})`]));
      await insert(m, 'stop', { stop_id: 'text', feed_id: 'text', stop_code: 'text', stop_name: 'text', stop_desc: 'text', stop_lat: 'float8', stop_lon: 'float8', location_type: 'int', parent_station: 'text', wheelchair_boarding: 'int' },
        feed.stops.map((s) => [s.stopId, feedId, s.code, s.name, s.desc, s.lat, s.lon, s.locationType, s.parentStation, s.wheelchairBoarding]));
      const patternIds = feed.patterns.map(() => randomUUID());
      await insert(m, 'route_pattern', { pattern_id: 'uuid', feed_id: 'text', route_id: 'text', direction_id: 'int', shape_id: 'text' },
        feed.patterns.map((p, i) => [patternIds[i], feedId, p.routeId, p.directionId, p.shapeId]));
      await insert(m, 'route_pattern_stop', { pattern_id: 'uuid', stop_sequence: 'int', stop_id: 'text' },
        feed.patterns.flatMap((p, i) => p.stopIds.map((stopId, n) => [patternIds[i], n + 1, stopId])));
      await insert(m, 'trip', { trip_id: 'text', feed_id: 'text', pattern_id: 'uuid', trip_headsign: 'text', wheelchair_accessible: 'int' },
        feed.trips.map((t) => [t.tripId, feedId, patternIds[t.pattern], t.headsign, t.wheelchairAccessible]));
      await m.query('INSERT INTO network_staging.staged_feed (feed_id, feed_version_id) VALUES ($1, $2)', [
        feedId, version.feedVersionId,
      ]);
    });
  }

  async stagedVersionId(feedId: string): Promise<string | null> {
    const rows = await this.ds.query('SELECT feed_version_id AS id FROM network_staging.staged_feed WHERE feed_id = $1', [feedId]);
    return rows[0]?.id ?? null;
  }

  async snapshot(feedId: string, from: 'active' | 'staged'): Promise<FeedSnapshot> {
    const s = from === 'active' ? 'network' : 'network_staging';
    // El recorrido compara trazado y paradas, no pattern_id: cambia en cada carga.
    const routes = await this.ds.query(
      `WITH pattern AS (
         SELECT p.route_id, concat_ws('|', p.direction_id, md5(ST_AsBinary(g.geom)),
                  (SELECT string_agg(ps.stop_id, '>' ORDER BY ps.stop_sequence)
                     FROM ${s}.route_pattern_stop ps WHERE ps.pattern_id = p.pattern_id)) AS path
           FROM ${s}.route_pattern p
           LEFT JOIN ${s}.shape g ON g.shape_id = p.shape_id AND g.feed_id = p.feed_id
          WHERE p.feed_id = $1)
       SELECT r.route_id AS id, coalesce(r.route_short_name, r.route_long_name) AS label,
              md5(concat_ws('|', r.agency_id, coalesce(r.route_short_name, ''), coalesce(r.route_long_name, ''),
                coalesce(r.route_desc, ''), r.route_type, coalesce(r.route_color, ''),
                coalesce(r.route_text_color, ''), coalesce(r.route_sort_order::text, ''))) AS data,
              md5((SELECT string_agg(path, ';' ORDER BY path COLLATE "C") FROM pattern WHERE route_id = r.route_id)) AS path
         FROM ${s}.route r WHERE r.feed_id = $1 ORDER BY r.route_id`,
      [feedId],
    );
    const stops = await this.ds.query(
      `SELECT stop_id AS id, coalesce(stop_name, stop_id) AS label,
              md5(concat_ws('|', coalesce(stop_code, ''), coalesce(stop_name, ''), coalesce(stop_desc, ''),
                location_type, coalesce(parent_station, ''), wheelchair_boarding)) AS data,
              concat_ws(',', stop_lat, stop_lon) AS position
         FROM ${s}.stop WHERE feed_id = $1 ORDER BY stop_id`,
      [feedId],
    );
    const ids = async (table: string): Promise<string[]> =>
      (await this.ds.query(`SELECT ${table}_id AS id FROM ${s}.${table} WHERE feed_id = $1`, [feedId])).map(
        (r: { id: string }) => r.id,
      );
    type Row = Record<'id' | 'label' | 'data' | 'path' | 'position', string>;
    return {
      routes: routes.map((r: Row) => ({ id: r.id, label: r.label, aspects: { datos: r.data, recorrido: r.path } })),
      stops: stops.map((r: Row) => ({ id: r.id, label: r.label, aspects: { datos: r.data, posicion: r.position } })),
      shapeIds: await ids('shape'),
      tripIds: await ids('trip'),
    };
  }

  async idsUsedByOtherFeeds(feedId: string): Promise<string[]> {
    const queries = ['agency', 'route', 'shape', 'stop', 'trip'].map(
      (t) => `SELECT '${t}:' || a.${t}_id AS id FROM network.${t} a
                JOIN network_staging.${t} s ON s.${t}_id = a.${t}_id AND s.feed_id = $1
               WHERE a.feed_id <> $1`,
    );
    const rows: { id: string }[] = await this.ds.query(`${queries.join(' UNION ALL ')} ORDER BY id`, [feedId]);
    return rows.map((r) => r.id);
  }

  activate(version: FeedVersion, approvedBy: string): Promise<void> {
    const { feedId, feedVersionId } = version;
    return this.exclusive(async (m) => {
      // Dentro del bloqueo: otra carga pudo preparar otra version desde que se reviso.
      const staged = await m.query('SELECT feed_version_id AS id FROM network_staging.staged_feed WHERE feed_id = $1', [feedId]);
      if (staged[0]?.id !== feedVersionId) {
        throw new ConflictError('La version no esta preparada', { feedId, version: version.version });
      }
      for (const [table] of [...TABLES].reverse()) {
        await m.query(`DELETE FROM network.${table} WHERE feed_id = $1`, [feedId]);
      }
      for (const [table, columns] of TABLES) {
        await m.query(
          `INSERT INTO network.${table} (${columns}) SELECT ${columns} FROM network_staging.${table} WHERE feed_id = $1`,
          [feedId],
        );
      }
      await m.query(
        `INSERT INTO network.route_pattern_stop (pattern_id, stop_sequence, stop_id)
         SELECT ps.pattern_id, ps.stop_sequence, ps.stop_id
           FROM network_staging.route_pattern_stop ps
           JOIN network_staging.route_pattern p USING (pattern_id) WHERE p.feed_id = $1`,
        [feedId],
      );
      await m.query('UPDATE network.feed_version SET is_active = false WHERE feed_id = $1 AND is_active', [feedId]);
      await m.query(
        `UPDATE network.feed_version SET is_active = true, published_at = now(), published_by = $2
          WHERE feed_version_id = $1`,
        [feedVersionId, approvedBy],
      );
      await this.clearStaging(m, feedId);
      for (const table of [...TABLES.map(([t]) => t), 'route_pattern_stop']) await m.query(`ANALYZE network.${table}`);
    });
  }

  private async clearStaging(m: EntityManager, feedId: string): Promise<void> {
    for (const table of ['staged_feed', ...TABLES.map(([t]) => t)]) {
      await m.query(`DELETE FROM network_staging.${table} WHERE feed_id = $1`, [feedId]);
    }
  }

  /** Una transaccion a la vez entre todos los procesos que cargan GTFS. */
  private exclusive<T>(work: (m: EntityManager) => Promise<T>): Promise<T> {
    return this.ds.transaction(async (m) => {
      const [{ locked }] = await m.query("SELECT pg_try_advisory_xact_lock(hashtext('network-gtfs')) AS locked");
      if (!locked) throw new UnavailableError('Hay otra carga de GTFS en curso');
      return work(m);
    });
  }
}

/** Inserta en bloque: un arreglo por columna, en vez de un parametro por valor. */
async function insert(m: EntityManager, table: string, columns: Record<string, string>, rows: unknown[][]): Promise<void> {
  const names = Object.keys(columns);
  await m.query(
    `INSERT INTO network_staging.${table} (${names.join(', ')})
     SELECT ${names.map((c) => (c === 'geom' ? 'geom::geometry' : c)).join(', ')}
       FROM unnest(${names.map((c, i) => `$${i + 1}::${columns[c]}[]`).join(', ')}) AS t (${names.join(', ')})`,
    names.map((_, i) => rows.map((r) => r[i])),
  );
}
