import { RouteInfo, RouteMap, Stop } from '../domain/entities/network-catalog.entity';

/** [minLon, minLat, maxLon, maxLat] (RFC 7946, seccion 5). */
export type BBox = [number, number, number, number];

type Position = [lon: number, lat: number];

export interface ShapeFeature {
  type: 'Feature';
  id: string;
  geometry: { type: 'LineString'; coordinates: Position[] };
  properties: { kind: 'shape'; shapeId: string; routeId: string; color: string | null };
}

export interface StopFeature {
  type: 'Feature';
  id: string;
  geometry: { type: 'Point'; coordinates: Position };
  properties: Omit<Stop, 'lat' | 'lon'> & { kind: 'stop'; sequence: number };
}

/**
 * FeatureCollection de una ruta. `route`, `gtfsVersion` y `bbox` son miembros extra que RFC 7946
 * permite: los lectores de GeoJSON los ignoran y el mapa los usa para el estilo y el encuadre.
 */
export interface RouteFeatureCollection {
  type: 'FeatureCollection';
  gtfsVersion: string;
  route: RouteInfo;
  bbox?: BBox;
  features: (ShapeFeature | StopFeature)[];
}

/** Redondeo a 6 decimales (~0,1 m): de sobra para un mapa y aligera la respuesta. */
const round = (x: number) => Math.round(x * 1e6) / 1e6;

function bboxOf(positions: Position[]): BBox | undefined {
  if (positions.length === 0) return undefined;
  let [minLon, minLat] = positions[0];
  let [maxLon, maxLat] = positions[0];
  for (const [lon, lat] of positions) {
    minLon = Math.min(minLon, lon);
    minLat = Math.min(minLat, lat);
    maxLon = Math.max(maxLon, lon);
    maxLat = Math.max(maxLat, lat);
  }
  return [minLon, minLat, maxLon, maxLat];
}

/** Convierte la ruta a GeoJSON. Ojo: GeoJSON va en [lon, lat], el dominio en [lat, lon]. */
export function toRouteGeoJson(map: RouteMap): RouteFeatureCollection {
  const shapes: ShapeFeature[] = map.shapes.map((s) => ({
    type: 'Feature',
    id: `shape:${s.shapeId}`,
    geometry: { type: 'LineString', coordinates: s.points.map(([lat, lon]) => [round(lon), round(lat)]) },
    properties: { kind: 'shape', shapeId: s.shapeId, routeId: map.route.routeId, color: map.route.color },
  }));
  const stops: StopFeature[] = map.stops.map(({ lat, lon, ...stop }, i) => ({
    type: 'Feature',
    id: `stop:${stop.stopId}`,
    geometry: { type: 'Point', coordinates: [round(lon), round(lat)] },
    properties: { kind: 'stop', sequence: i + 1, ...stop },
  }));
  const bbox = bboxOf([...shapes.flatMap((f) => f.geometry.coordinates), ...stops.map((f) => f.geometry.coordinates)]);
  return {
    type: 'FeatureCollection',
    gtfsVersion: map.version,
    route: map.route,
    ...(bbox ? { bbox } : {}),
    features: [...shapes, ...stops],
  };
}
