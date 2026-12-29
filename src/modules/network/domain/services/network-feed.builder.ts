import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { NetworkFeed, RawFeed } from '../entities/network-feed.entity';
import { buildRoutePatterns } from './route-patterns';

const orNull = (v: string | undefined) => v || null;
const hexColor = (v: string | undefined) => (v && /^[0-9a-f]{6}$/i.test(v) ? v : null);

/** Convierte un GTFS ya validado (validateFeed sin errores) en lo que se guarda. */
export function buildNetworkFeed(raw: RawFeed): NetworkFeed {
  const points = new Map<string, { sequence: number; point: LatLon }[]>();
  for (const s of raw.shapes) {
    let list = points.get(s.shape_id);
    if (!list) points.set(s.shape_id, (list = []));
    list.push({ sequence: Number(s.shape_pt_sequence), point: [Number(s.shape_pt_lat), Number(s.shape_pt_lon)] });
  }
  return {
    agencies: raw.agencies.map((a) => ({
      agencyId: a.agency_id,
      name: a.agency_name,
      url: a.agency_url,
      timezone: a.agency_timezone,
      lang: orNull(a.agency_lang),
      phone: orNull(a.agency_phone),
    })),
    routes: raw.routes.map((r) => ({
      routeId: r.route_id,
      // GTFS permite omitirla cuando el feed tiene una sola agencia.
      agencyId: r.agency_id || raw.agencies[0].agency_id,
      shortName: orNull(r.route_short_name),
      longName: orNull(r.route_long_name),
      desc: orNull(r.route_desc),
      type: Number(r.route_type),
      color: hexColor(r.route_color),
      textColor: hexColor(r.route_text_color),
      sortOrder: r.route_sort_order ? Number(r.route_sort_order) : null,
    })),
    shapes: [...points].map(([shapeId, list]) => ({
      shapeId,
      points: list.sort((a, b) => a.sequence - b.sequence).map((x) => x.point),
    })),
    stops: raw.stops.map((s) => ({
      stopId: s.stop_id,
      code: orNull(s.stop_code),
      name: orNull(s.stop_name),
      desc: orNull(s.stop_desc),
      lat: Number(s.stop_lat),
      lon: Number(s.stop_lon),
      locationType: Number(s.location_type || 0),
      parentStation: orNull(s.parent_station),
      wheelchairBoarding: Number(s.wheelchair_boarding || 0),
    })),
    ...buildRoutePatterns(raw.trips, raw.tripStops),
  };
}
