import { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';

/** Filas de las tablas GTFS que necesita el catalogo (ya leidas del CSV). */
export interface GtfsTables {
  routes: Record<string, string>[];
  trips: Record<string, string>[];
  shapes: Record<string, string>[];
  /** Opcionales: sin ellas el catalogo no tiene paraderos. */
  stops?: Record<string, string>[];
  stopTimes?: Iterable<Record<string, string>>;
}

export interface NetworkCatalogSummary {
  version: string;
  routes: number;
  trips: number;
  shapes: number;
  stops: number;
}

/** Datos de presentacion de una ruta (routes.txt). */
export interface RouteInfo {
  routeId: string;
  shortName: string | null;
  longName: string | null;
  /** route_type de GTFS (3 = bus, 1 = metro, ...). */
  type: number;
  /** Hex sin '#', o null si el GTFS no lo define. */
  color: string | null;
  textColor: string | null;
}

/** wheelchair_boarding de GTFS: 0/vacio = sin informacion, 1 = accesible, 2 = no accesible. */
export type WheelchairBoarding = 'UNKNOWN' | 'ACCESSIBLE' | 'NOT_ACCESSIBLE';

export interface Stop {
  stopId: string;
  code: string | null;
  name: string;
  desc: string | null;
  lat: number;
  lon: number;
  wheelchairBoarding: WheelchairBoarding;
}

export interface RouteShape {
  shapeId: string;
  points: readonly LatLon[];
}

/** Lo que hace falta para dibujar una ruta: sus trazados y sus paraderos en orden de recorrido. */
export interface RouteMap {
  version: string;
  route: RouteInfo;
  shapes: RouteShape[];
  stops: Stop[];
}

/** Orden de las rutas en listas: por nombre corto, con los numeros en orden (2 antes que 10). */
export const compareRoutes = (a: RouteInfo, b: RouteInfo): number =>
  (a.shortName ?? a.routeId).localeCompare(b.shortName ?? b.routeId, 'es', { numeric: true }) ||
  a.routeId.localeCompare(b.routeId);

const orNull = (v: string | undefined) => (v ? v : null);

function wheelchairBoarding(v: string | undefined): WheelchairBoarding {
  if (v === '1') return 'ACCESSIBLE';
  if (v === '2') return 'NOT_ACCESSIBLE';
  return 'UNKNOWN';
}

/**
 * Catalogo de la red (GTFS estatico) de una version: rutas, viajes, trazados y paraderos.
 * Es de solo lectura: una version nueva del GTFS produce un catalogo nuevo.
 */
export class NetworkCatalog {
  private readonly routes = new Map<string, RouteInfo>();
  private readonly tripRoute = new Map<string, string>();
  private readonly tripShape = new Map<string, string>();
  private readonly routeTrips = new Map<string, string[]>();
  private readonly shapes = new Map<string, LatLon[]>();
  private readonly stops = new Map<string, Stop>();
  /** Paraderos de cada viaje, ordenados por stop_sequence. Los viajes iguales comparten la lista. */
  private readonly tripStops = new Map<string, readonly string[]>();

  constructor(
    readonly version: string,
    tables: GtfsTables,
  ) {
    for (const r of tables.routes) {
      this.routes.set(r.route_id, {
        routeId: r.route_id,
        shortName: orNull(r.route_short_name),
        longName: orNull(r.route_long_name),
        type: Number(r.route_type),
        color: orNull(r.route_color),
        textColor: orNull(r.route_text_color),
      });
    }
    for (const t of tables.trips) {
      this.tripRoute.set(t.trip_id, t.route_id);
      if (t.shape_id) this.tripShape.set(t.trip_id, t.shape_id);
      const ofRoute = this.routeTrips.get(t.route_id);
      if (ofRoute) ofRoute.push(t.trip_id);
      else this.routeTrips.set(t.route_id, [t.trip_id]);
    }
    const points = new Map<string, { seq: number; p: LatLon }[]>();
    for (const s of tables.shapes) {
      const list = points.get(s.shape_id) ?? [];
      list.push({ seq: Number(s.shape_pt_sequence), p: [Number(s.shape_pt_lat), Number(s.shape_pt_lon)] });
      points.set(s.shape_id, list);
    }
    for (const [id, list] of points) this.shapes.set(id, list.sort((a, b) => a.seq - b.seq).map((x) => x.p));

    for (const s of tables.stops ?? []) {
      // Solo paradas o andenes (location_type 0/vacio): estaciones y entradas no se dibujan como paraderos.
      if (s.location_type && s.location_type !== '0') continue;
      this.stops.set(s.stop_id, {
        stopId: s.stop_id,
        code: orNull(s.stop_code),
        name: s.stop_name ?? '',
        desc: orNull(s.stop_desc),
        lat: Number(s.stop_lat),
        lon: Number(s.stop_lon),
        wheelchairBoarding: wheelchairBoarding(s.wheelchair_boarding),
      });
    }
    // Cada id se guarda una sola vez: stop_times lo repite en cientos de miles de filas.
    const ids = new Map<string, string>();
    const intern = (id: string) => ids.get(id) ?? (ids.set(id, id), id);
    const calls = new Map<string, { seq: number; stopId: string }[]>();
    for (const st of tables.stopTimes ?? []) {
      let list = calls.get(st.trip_id);
      if (!list) calls.set(st.trip_id, (list = []));
      list.push({ seq: Number(st.stop_sequence), stopId: intern(st.stop_id) });
    }
    const sequences = new Map<string, readonly string[]>();
    for (const [trip, list] of calls) {
      const stopIds = list.sort((a, b) => a.seq - b.seq).map((x) => x.stopId);
      const key = JSON.stringify(stopIds);
      let shared = sequences.get(key);
      if (!shared) sequences.set(key, (shared = stopIds));
      this.tripStops.set(trip, shared);
      calls.delete(trip); // libera las filas del viaje a medida que se resume
    }
  }

  hasRoute(routeId: string): boolean {
    return this.routes.has(routeId);
  }

  /** Rutas del catalogo, ordenadas por nombre corto. */
  listRoutes(): RouteInfo[] {
    return [...this.routes.values()].sort(compareRoutes);
  }

  /** route_id del viaje, o null si el viaje no existe. */
  routeOfTrip(tripId: string): string | null {
    return this.tripRoute.get(tripId) ?? null;
  }

  /** Trazado del viaje (shapes.txt), o null si no tiene. */
  shapeOfTrip(tripId: string): readonly LatLon[] | null {
    const id = this.tripShape.get(tripId);
    return id ? this.shapes.get(id) ?? null : null;
  }

  /** Viajes de la ruta. */
  tripsOfRoute(routeId: string): readonly string[] {
    return this.routeTrips.get(routeId) ?? [];
  }

  /**
   * Trazados y paraderos de la ruta, o null si no existe. Los paraderos van sin repetir, en el
   * orden en que los recorre el primer viaje que los visita.
   */
  routeMap(routeId: string): RouteMap | null {
    const route = this.routes.get(routeId);
    if (!route) return null;
    const trips = this.tripsOfRoute(routeId);

    const shapeIds = [...new Set(trips.map((t) => this.tripShape.get(t)).filter((s): s is string => !!s))];
    const shapes = shapeIds.flatMap((shapeId) => {
      const points = this.shapes.get(shapeId);
      return points ? [{ shapeId, points }] : [];
    });

    const stopIds = [...new Set(trips.flatMap((t) => this.tripStops.get(t) ?? []))];
    const stops = stopIds.flatMap((id) => {
      const stop = this.stops.get(id);
      return stop ? [stop] : [];
    });

    return { version: this.version, route, shapes, stops };
  }

  get summary(): NetworkCatalogSummary {
    return {
      version: this.version,
      routes: this.routes.size,
      trips: this.tripRoute.size,
      shapes: this.shapes.size,
      stops: this.stops.size,
    };
  }
}
