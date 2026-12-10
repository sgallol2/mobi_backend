import { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';

/** Filas de las tablas GTFS que necesita el catalogo (ya leidas del CSV). */
export interface GtfsTables {
  routes: Record<string, string>[];
  trips: Record<string, string>[];
  shapes: Record<string, string>[];
}

export interface NetworkCatalogSummary {
  version: string;
  routes: number;
  trips: number;
  shapes: number;
}

/**
 * Catalogo de la red (GTFS estatico) de una version: rutas, viajes y trazados.
 * Es de solo lectura: una version nueva del GTFS produce un catalogo nuevo.
 */
export class NetworkCatalog {
  private readonly routes = new Set<string>();
  private readonly tripRoute = new Map<string, string>();
  private readonly tripShape = new Map<string, string>();
  private readonly routeTrips = new Map<string, string[]>();
  private readonly shapes = new Map<string, LatLon[]>();

  constructor(
    readonly version: string,
    tables: GtfsTables,
  ) {
    for (const r of tables.routes) this.routes.add(r.route_id);
    for (const t of tables.trips) {
      this.tripRoute.set(t.trip_id, t.route_id);
      if (t.shape_id) this.tripShape.set(t.trip_id, t.shape_id);
      this.routeTrips.set(t.route_id, [...(this.routeTrips.get(t.route_id) ?? []), t.trip_id]);
    }
    const points = new Map<string, { seq: number; p: LatLon }[]>();
    for (const s of tables.shapes) {
      const list = points.get(s.shape_id) ?? [];
      list.push({ seq: Number(s.shape_pt_sequence), p: [Number(s.shape_pt_lat), Number(s.shape_pt_lon)] });
      points.set(s.shape_id, list);
    }
    for (const [id, list] of points) this.shapes.set(id, list.sort((a, b) => a.seq - b.seq).map((x) => x.p));
  }

  hasRoute(routeId: string): boolean {
    return this.routes.has(routeId);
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

  get summary(): NetworkCatalogSummary {
    return { version: this.version, routes: this.routes.size, trips: this.tripRoute.size, shapes: this.shapes.size };
  }
}
