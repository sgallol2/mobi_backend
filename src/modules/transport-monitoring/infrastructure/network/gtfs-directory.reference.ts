import { existsSync, readFileSync } from 'fs';
import { join } from 'path';
import { LatLon } from '../../domain/geo';
import { NetworkCatalog } from '../../domain/network-match';
import { NetworkReference } from '../../application/ports';

/** CSV de GTFS (RFC 4180: comillas dobles, comas y saltos de linea dentro de campos). */
export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = '';
  let quoted = false;
  const src = text.replace(/^﻿/, '');
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (quoted) {
      if (c === '"' && src[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ',') { row.push(field); field = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && src[i + 1] === '\n') i++;
      row.push(field); field = '';
      if (row.some((x) => x !== '')) rows.push(row);
      row = [];
    } else field += c;
  }
  if (field !== '' || row.length) { row.push(field); if (row.some((x) => x !== '')) rows.push(row); }
  const [header, ...data] = rows;
  if (!header) return [];
  const keys = header.map((h) => h.trim());
  return data.map((r) => Object.fromEntries(keys.map((k, i) => [k, (r[i] ?? '').trim()])));
}

export class GtfsCatalog implements NetworkCatalog {
  private readonly routes = new Set<string>();
  private readonly tripRoute = new Map<string, string>();
  private readonly tripShape = new Map<string, string>();
  private readonly routeTrips = new Map<string, string[]>();
  private readonly shapes = new Map<string, LatLon[]>();

  constructor(
    readonly version: string,
    tables: { routes: Record<string, string>[]; trips: Record<string, string>[]; shapes: Record<string, string>[] },
  ) {
    for (const r of tables.routes) this.routes.add(r.route_id);
    for (const t of tables.trips) {
      this.tripRoute.set(t.trip_id, t.route_id);
      if (t.shape_id) this.tripShape.set(t.trip_id, t.shape_id);
      this.routeTrips.set(t.route_id, [...(this.routeTrips.get(t.route_id) ?? []), t.trip_id]);
    }
    const pts = new Map<string, { seq: number; p: LatLon }[]>();
    for (const s of tables.shapes) {
      const list = pts.get(s.shape_id) ?? [];
      list.push({ seq: Number(s.shape_pt_sequence), p: [Number(s.shape_pt_lat), Number(s.shape_pt_lon)] });
      pts.set(s.shape_id, list);
    }
    for (const [id, list] of pts) this.shapes.set(id, list.sort((a, b) => a.seq - b.seq).map((x) => x.p));
  }

  hasRoute(routeId: string): boolean {
    return this.routes.has(routeId);
  }
  routeOfTrip(tripId: string): string | null {
    return this.tripRoute.get(tripId) ?? null;
  }
  shapeOfTrip(tripId: string): readonly LatLon[] | null {
    const id = this.tripShape.get(tripId);
    return id ? this.shapes.get(id) ?? null : null;
  }
  tripsOfRoute(routeId: string): readonly string[] {
    return this.routeTrips.get(routeId) ?? [];
  }
  get summary() {
    return { version: this.version, routes: this.routes.size, trips: this.tripRoute.size, shapes: this.shapes.size };
  }
}

/**
 * Adaptador provisional del puerto hacia Gestion de la Red: lee un GTFS descomprimido de disco
 * (routes, trips, shapes, feed_info). Cuando exista el servicio de Red, se reemplaza por un
 * cliente gRPC o una cache alimentada por eventos, sin tocar el caso de uso.
 */
export class GtfsDirectoryReference implements NetworkReference {
  private readonly catalog: GtfsCatalog | null;

  constructor(dir: string | undefined) {
    this.catalog = dir ? GtfsDirectoryReference.load(dir) : null;
  }

  static load(dir: string): GtfsCatalog {
    const read = (name: string, required = true) => {
      const p = join(dir, name);
      if (!existsSync(p)) {
        if (required) throw new Error(`Falta ${name} en ${dir}`);
        return [];
      }
      return parseCsv(readFileSync(p, 'utf8'));
    };
    const info = read('feed_info.txt', false);
    return new GtfsCatalog(info[0]?.feed_version ?? '', {
      routes: read('routes.txt'),
      trips: read('trips.txt'),
      shapes: read('shapes.txt', false),
    });
  }

  current(): GtfsCatalog | null {
    return this.catalog;
  }
}
