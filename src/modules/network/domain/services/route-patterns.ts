import type { FeedTrip, GtfsRow, RoutePattern } from '../entities/network-feed.entity';

/**
 * Orden de paradas de cada viaje. Recibe stop_times fila a fila y guarda solo el orden y la parada;
 * cada stop_id se guarda una vez, porque el archivo lo repite cientos de miles de veces.
 */
export class TripStops {
  private readonly ids = new Map<string, string>();
  private readonly calls = new Map<string, { sequences: number[]; stopIds: string[] }>();
  private readonly invalid: string[] = [];

  add(tripId: string, stopSequence: string, stopId: string): void {
    const sequence = Number(stopSequence);
    if (!tripId || !stopId || !/^\d+$/.test(stopSequence)) {
      this.invalid.push(tripId || '(sin trip_id)');
      return;
    }
    let shared = this.ids.get(stopId);
    if (shared === undefined) this.ids.set(stopId, (shared = stopId));
    let trip = this.calls.get(tripId);
    if (!trip) this.calls.set(tripId, (trip = { sequences: [], stopIds: [] }));
    trip.sequences.push(sequence);
    trip.stopIds.push(shared);
  }

  /** Paradas del viaje en orden de recorrido; vacio si no tiene. */
  stopsOf(tripId: string): readonly string[] {
    const trip = this.calls.get(tripId);
    if (!trip) return [];
    const { sequences, stopIds } = trip;
    if (sequences.every((s, i) => i === 0 || s > sequences[i - 1])) return stopIds;
    return sequences
      .map((sequence, i) => ({ sequence, stopId: stopIds[i] }))
      .sort((a, b) => a.sequence - b.sequence)
      .map((x) => x.stopId);
  }

  hasRepeatedSequence(tripId: string): boolean {
    const sequences = this.calls.get(tripId)?.sequences ?? [];
    return new Set(sequences).size !== sequences.length;
  }

  get tripIds(): Iterable<string> {
    return this.calls.keys();
  }

  get stopIds(): Iterable<string> {
    return this.ids.keys();
  }

  /** Viajes con filas sin ids o con un stop_sequence que no es un entero. */
  get invalidRows(): readonly string[] {
    return this.invalid;
  }
}

/**
 * Agrupa los viajes por ruta, sentido, trazado y paradas. Casi 100.000 viajes se reducen a unos
 * cientos de patrones, que es lo que leen el mapa y monitoring.
 */
export function buildRoutePatterns(
  trips: GtfsRow[],
  tripStops: TripStops,
): { patterns: RoutePattern[]; trips: FeedTrip[] } {
  const patterns: RoutePattern[] = [];
  const index = new Map<string, number>();
  const feedTrips = trips.map((t): FeedTrip => {
    const stopIds = tripStops.stopsOf(t.trip_id);
    const key = JSON.stringify([t.route_id, t.direction_id ?? '', t.shape_id ?? '', stopIds]);
    let pattern = index.get(key);
    if (pattern === undefined) {
      pattern = patterns.length;
      index.set(key, pattern);
      patterns.push({
        routeId: t.route_id,
        directionId: t.direction_id ? Number(t.direction_id) : null,
        shapeId: t.shape_id || null,
        stopIds,
      });
    }
    return {
      tripId: t.trip_id,
      pattern,
      headsign: t.trip_headsign || null,
      wheelchairAccessible: Number(t.wheelchair_accessible || 0),
    };
  });
  return { patterns, trips: feedTrips };
}
