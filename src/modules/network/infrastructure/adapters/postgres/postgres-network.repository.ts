import { Injectable } from '@nestjs/common';
import { InjectDataSource } from '@nestjs/typeorm';
import { DataSource } from 'typeorm';
import type { LatLon } from '../../../../../shared/domain/value-objects/geo-point.vo';
import type { ActiveFeed, NetworkRepository } from '../../../application/ports/network.repository';
import {
  compareRoutes,
  RouteInfo,
  RouteMap,
  Stop,
  WheelchairBoarding,
} from '../../../domain/entities/network-catalog.entity';
import type { RouteLine } from '../../../domain/entities/route-line.entity';

const ROUTE_COLUMNS = `r.route_id AS "routeId", r.route_short_name AS "shortName", r.route_long_name AS "longName",
  r.route_type AS type, r.route_color AS color, r.route_text_color AS "textColor"`;

/** wheelchair_boarding de GTFS: 0, 1 y 2. */
const WHEELCHAIR: WheelchairBoarding[] = ['UNKNOWN', 'ACCESSIBLE', 'NOT_ACCESSIBLE'];

@Injectable()
export class PostgresNetworkRepository implements NetworkRepository {
  constructor(@InjectDataSource() private readonly ds: DataSource) {}

  activeFeeds(): Promise<ActiveFeed[]> {
    return this.ds.query(
      'SELECT feed_id AS "feedId", version FROM network.feed_version WHERE is_active ORDER BY feed_id',
    );
  }

  async listRoutes(): Promise<RouteInfo[]> {
    const routes: RouteInfo[] = await this.ds.query(`SELECT ${ROUTE_COLUMNS} FROM network.route r`);
    return routes.sort(compareRoutes);
  }

  async findRouteMap(routeId: string): Promise<RouteMap | null> {
    return (await this.routeMaps(routeId))[0] ?? null;
  }

  listRouteMaps(): Promise<RouteMap[]> {
    return this.routeMaps(null);
  }

  findRouteLines(routeIds: string[]): Promise<RouteLine[]> {
    return this.ds.transaction('REPEATABLE READ', async (m) => {
      const routes: Pick<RouteLine, 'routeId' | 'feedId' | 'version'>[] = await m.query(
        `SELECT r.route_id AS "routeId", r.feed_id AS "feedId", v.version
           FROM network.route r JOIN network.feed_version v ON v.feed_id = r.feed_id AND v.is_active
          WHERE r.route_id = ANY($1)`,
        [routeIds],
      );
      const shapes: { routeId: string; id: string; line: string }[] = await m.query(
        `SELECT p.route_id AS "routeId", s.shape_id AS id, ST_AsGeoJSON(s.geom, 15) AS line
           FROM (SELECT DISTINCT route_id, shape_id FROM network.route_pattern WHERE route_id = ANY($1)) p
           JOIN network.shape s USING (shape_id)`,
        [routeIds],
      );
      const trips: { routeId: string; id: string; shapeId: string | null }[] = await m.query(
        `SELECT p.route_id AS "routeId", t.trip_id AS id, p.shape_id AS "shapeId"
           FROM network.route_pattern p JOIN network.trip t USING (pattern_id) WHERE p.route_id = ANY($1)`,
        [routeIds],
      );
      const lines = new Map(routes.map((r) => [r.routeId, { ...r, shapes: new Map<string, LatLon[]>(), trips: new Map<string, string | null>() }]));
      for (const s of shapes) lines.get(s.routeId)!.shapes.set(s.id, toPoints(s.line));
      for (const t of trips) lines.get(t.routeId)!.trips.set(t.id, t.shapeId);
      return [...lines.values()];
    });
  }

  private routeMaps(routeId: string | null): Promise<RouteMap[]> {
    // Una sola foto de la base: si se activa una version entre dos consultas, no se mezclan.
    return this.ds.transaction('REPEATABLE READ', async (m) => {
      const routes: (RouteInfo & { version: string })[] = await m.query(
        `SELECT ${ROUTE_COLUMNS}, v.version
           FROM network.route r JOIN network.feed_version v ON v.feed_id = r.feed_id AND v.is_active
          WHERE $1::text IS NULL OR r.route_id = $1`,
        [routeId],
      );
      if (!routes.length) return [];
      // Primero el recorrido con mas paradas de cada sentido: las variantes cortas no alteran el orden.
      const patterns: { routeId: string; shapeId: string | null; stopIds: string[] }[] = await m.query(
        `SELECT p.route_id AS "routeId", p.shape_id AS "shapeId",
                array_remove(array_agg(ps.stop_id ORDER BY ps.stop_sequence), NULL) AS "stopIds"
           FROM network.route_pattern p LEFT JOIN network.route_pattern_stop ps USING (pattern_id)
          WHERE $1::text IS NULL OR p.route_id = $1
          GROUP BY p.pattern_id
          ORDER BY p.direction_id NULLS FIRST, count(ps.stop_id) DESC, p.shape_id, 3`,
        [routeId],
      );
      const shapes: { id: string; line: string }[] = await m.query(
        `SELECT shape_id AS id, ST_AsGeoJSON(geom, 15) AS line FROM network.shape
          WHERE $1::text IS NULL OR shape_id IN (SELECT shape_id FROM network.route_pattern WHERE route_id = $1)`,
        [routeId],
      );
      // Solo paradas o andenes (location_type 0): estaciones y entradas no se dibujan como paraderos.
      const stops: (Omit<Stop, 'wheelchairBoarding'> & { wheelchair: number })[] = await m.query(
        `SELECT stop_id AS "stopId", stop_code AS code, coalesce(stop_name, '') AS name, stop_desc AS "desc",
                stop_lat AS lat, stop_lon AS lon, wheelchair_boarding AS wheelchair
           FROM network.stop
          WHERE location_type = 0 AND ($1::text IS NULL OR stop_id IN (
                  SELECT ps.stop_id FROM network.route_pattern_stop ps
                    JOIN network.route_pattern p USING (pattern_id) WHERE p.route_id = $1))`,
        [routeId],
      );

      const pointsOf = new Map(shapes.map((s) => [s.id, toPoints(s.line)]));
      const stopOf = new Map(
        stops.map(({ wheelchair, ...s }): [string, Stop] => [s.stopId, { ...s, wheelchairBoarding: WHEELCHAIR[wheelchair] }]),
      );
      const shapeIds = new Map<string, Set<string>>();
      const stopIds = new Map<string, Set<string>>();
      for (const p of patterns) {
        if (p.shapeId) addTo(shapeIds, p.routeId, [p.shapeId]);
        addTo(stopIds, p.routeId, p.stopIds);
      }
      return routes.sort(compareRoutes).map(({ version, ...route }) => ({
        version,
        route,
        shapes: [...(shapeIds.get(route.routeId) ?? [])].map((id) => ({ shapeId: id, points: pointsOf.get(id)! })),
        stops: [...(stopIds.get(route.routeId) ?? [])].flatMap((id) => stopOf.get(id) ?? []),
      }));
    });
  }
}

function toPoints(line: string): LatLon[] {
  const { coordinates } = JSON.parse(line) as { coordinates: [lon: number, lat: number][] };
  return coordinates.map(([lon, lat]) => [lat, lon]);
}

function addTo(sets: Map<string, Set<string>>, key: string, values: string[]): void {
  let set = sets.get(key);
  if (!set) sets.set(key, (set = new Set()));
  for (const v of values) set.add(v);
}
