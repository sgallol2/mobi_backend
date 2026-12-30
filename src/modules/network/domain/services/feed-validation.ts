import { isValidCoordinate } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { ValidationStatus } from '../entities/feed-version.entity';
import type { GtfsRow, RawFeed } from '../entities/network-feed.entity';

export interface FeedIssue {
  severity: 'ERROR' | 'WARNING';
  code: string;
  file: string;
  message: string;
  count: number;
  /** Hasta cinco ids afectados. */
  sample: string[];
}

const REQUIRED_FILES = ['agency.txt', 'routes.txt', 'trips.txt', 'stops.txt', 'stop_times.txt', 'shapes.txt'];
const SAMPLE = 5;

/** Number('') es 0: un campo vacio no es una coordenada. */
const validPosition = (lat?: string, lon?: string) => !!lat && !!lon && isValidCoordinate(Number(lat), Number(lon));

/** Largo de las columnas en la base (migracion InitNetwork). */
const MAX_LENGTH: Record<string, number> = {
  agency_id: 64, agency_name: 255, agency_timezone: 64, agency_lang: 16, agency_phone: 64,
  route_id: 64, route_short_name: 64, route_long_name: 255,
  shape_id: 64, stop_id: 64, stop_code: 64, stop_name: 255, parent_station: 64,
  trip_id: 128, trip_headsign: 255,
};

/**
 * Comprueba lo que la base y el mapa necesitan de un GTFS: archivos, ids, referencias, coordenadas y
 * valores. Los horarios y calendarios no se revisan aqui: los usa OTP.
 */
export function validateFeed(raw: RawFeed): FeedIssue[] {
  const issues: FeedIssue[] = [];
  const report = (severity: FeedIssue['severity'], code: string, file: string, message: string, ids: string[]) => {
    if (ids.length) issues.push({ severity, code, file, message, count: ids.length, sample: [...new Set(ids)].slice(0, SAMPLE) });
  };
  const error = (code: string, file: string, message: string, ids: string[]) => report('ERROR', code, file, message, ids);

  error('MISSING_FILE', 'gtfs.zip', 'Faltan archivos obligatorios', REQUIRED_FILES.filter((f) => !raw.files.has(f)));
  if (issues.length) return issues;

  const tables: [file: string, id: string, rows: GtfsRow[]][] = [
    ['agency.txt', 'agency_id', raw.agencies],
    ['routes.txt', 'route_id', raw.routes],
    ['stops.txt', 'stop_id', raw.stops],
    ['trips.txt', 'trip_id', raw.trips],
  ];
  const ids: Record<string, Set<string>> = { shape_id: new Set(raw.shapes.map((s) => s.shape_id)) };
  for (const [file, id, rows] of tables) {
    error('EMPTY_FILE', file, 'El archivo no tiene filas', rows.length ? [] : [file]);
    error('MISSING_ID', file, `Filas sin ${id}`, rows.flatMap((r, i) => (r[id] ? [] : [`fila ${i + 1}`])));
    const seen = new Set<string>();
    error('DUPLICATE_ID', file, `${id} repetido`, rows.map((r) => r[id]).filter((v) => v && (seen.has(v) || !seen.add(v))));
    ids[id] = seen;
  }
  for (const [file, id, rows] of [...tables, ['shapes.txt', 'shape_id', raw.shapes] as const]) {
    const columns = Object.keys(rows[0] ?? {}).filter((c) => c in MAX_LENGTH);
    error('VALUE_TOO_LONG', file, 'Textos mas largos de lo que admite la base',
      rows.filter((r) => columns.some((c) => (r[c]?.length ?? 0) > MAX_LENGTH[c])).map((r) => (r[id] ?? '').slice(0, 80)));
  }

  const { agencies, routes, stops, trips, tripStops } = raw;
  error('MISSING_VALUE', 'agency.txt', 'Agencias sin nombre, url o zona horaria',
    agencies.filter((a) => !a.agency_name || !a.agency_url || !a.agency_timezone).map((a) => a.agency_id));
  error('UNKNOWN_REFERENCE', 'routes.txt', 'Rutas con una agencia que no existe',
    routes.filter((r) => (r.agency_id ? !ids.agency_id.has(r.agency_id) : agencies.length !== 1)).map((r) => r.route_id));
  error('MISSING_VALUE', 'routes.txt', 'Rutas sin nombre corto ni largo',
    routes.filter((r) => !r.route_short_name && !r.route_long_name).map((r) => r.route_id));
  error('INVALID_VALUE', 'routes.txt', 'route_type o route_sort_order no es un entero',
    routes.filter((r) => !/^\d{1,4}$/.test(r.route_type ?? '') || !/^\d{0,9}$/.test(r.route_sort_order ?? '')).map((r) => r.route_id));

  error('INVALID_POSITION', 'stops.txt', 'Paradas con coordenadas invalidas',
    stops.filter((s) => !validPosition(s.stop_lat, s.stop_lon)).map((s) => s.stop_id));
  error('UNKNOWN_REFERENCE', 'stops.txt', 'Paradas con una estacion que no existe',
    stops.filter((s) => s.parent_station && !ids.stop_id.has(s.parent_station)).map((s) => s.stop_id));
  error('INVALID_VALUE', 'stops.txt', 'location_type o wheelchair_boarding fuera de rango',
    stops.filter((s) => !/^[0-4]?$/.test(s.location_type ?? '') || !/^[0-2]?$/.test(s.wheelchair_boarding ?? '')).map((s) => s.stop_id));

  error('INVALID_POSITION', 'shapes.txt', 'Trazados con puntos o secuencias invalidas',
    raw.shapes.filter((s) => !s.shape_id || !validPosition(s.shape_pt_lat, s.shape_pt_lon) || !/^\d+$/.test(s.shape_pt_sequence ?? '')).map((s) => s.shape_id));
  const pointCount = new Map<string, number>();
  for (const s of raw.shapes) pointCount.set(s.shape_id, (pointCount.get(s.shape_id) ?? 0) + 1);
  error('SHORT_SHAPE', 'shapes.txt', 'Trazados con menos de dos puntos',
    [...pointCount].filter(([, n]) => n < 2).map(([id]) => id));

  error('UNKNOWN_REFERENCE', 'trips.txt', 'Viajes con una ruta que no existe',
    trips.filter((t) => !ids.route_id.has(t.route_id)).map((t) => t.trip_id));
  error('UNKNOWN_REFERENCE', 'trips.txt', 'Viajes con un trazado que no existe',
    trips.filter((t) => t.shape_id && !ids.shape_id.has(t.shape_id)).map((t) => t.trip_id));
  error('INVALID_VALUE', 'trips.txt', 'direction_id o wheelchair_accessible fuera de rango',
    trips.filter((t) => !/^[01]?$/.test(t.direction_id ?? '') || !/^[0-2]?$/.test(t.wheelchair_accessible ?? '')).map((t) => t.trip_id));

  error('INVALID_VALUE', 'stop_times.txt', 'Filas sin ids o con stop_sequence invalido', [...tripStops.invalidRows]);
  error('UNKNOWN_REFERENCE', 'stop_times.txt', 'Horarios de viajes que no existen',
    [...tripStops.tripIds].filter((id) => !ids.trip_id.has(id)));
  error('UNKNOWN_REFERENCE', 'stop_times.txt', 'Horarios en paradas que no existen',
    [...tripStops.stopIds].filter((id) => !ids.stop_id.has(id)));
  error('DUPLICATE_SEQUENCE', 'stop_times.txt', 'Viajes que repiten stop_sequence',
    [...tripStops.tripIds].filter((id) => tripStops.hasRepeatedSequence(id)));

  // No impiden publicar, pero la ruta o el viaje quedan incompletos en el mapa.
  report('WARNING', 'TRIP_WITHOUT_SHAPE', 'trips.txt', 'Viajes sin trazado',
    trips.filter((t) => !t.shape_id).map((t) => t.trip_id));
  report('WARNING', 'TRIP_WITHOUT_STOPS', 'trips.txt', 'Viajes con menos de dos paradas',
    trips.filter((t) => tripStops.stopsOf(t.trip_id).length < 2).map((t) => t.trip_id));
  report('WARNING', 'STOP_WITHOUT_NAME', 'stops.txt', 'Paradas sin nombre: un lector de pantalla no puede anunciarlas',
    stops.filter((s) => !s.stop_name && !/^[34]$/.test(s.location_type ?? '')).map((s) => s.stop_id));
  const usedRoutes = new Set(trips.map((t) => t.route_id));
  report('WARNING', 'ROUTE_WITHOUT_TRIPS', 'routes.txt', 'Rutas sin viajes: no se pueden dibujar',
    routes.filter((r) => !usedRoutes.has(r.route_id)).map((r) => r.route_id));
  return issues;
}

export function statusOf(issues: FeedIssue[]): Exclude<ValidationStatus, 'PENDING'> {
  if (issues.some((i) => i.severity === 'ERROR')) return 'FAILED';
  return issues.length ? 'WARNINGS' : 'PASSED';
}
