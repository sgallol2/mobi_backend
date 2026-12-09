/** Geometria plana local: suficiente para distancias de decenas de metros en una ciudad. */

export type LatLon = readonly [lat: number, lon: number];

const R = 6_371_008.8; // radio medio de la Tierra (m)
const RAD = Math.PI / 180;

/** Proyeccion equirectangular alrededor de una latitud de referencia. */
function proyectar(p: LatLon, lat0: number): [number, number] {
  return [p[1] * RAD * R * Math.cos(lat0 * RAD), p[0] * RAD * R];
}

/** Distancia minima (m) de un punto a una polilinea. Infinity si la linea esta vacia. */
export function distanceToPolylineM(p: LatLon, line: readonly LatLon[]): number {
  if (line.length === 0) return Infinity;
  const lat0 = p[0];
  const [px, py] = proyectar(p, lat0);
  if (line.length === 1) {
    const [x, y] = proyectar(line[0], lat0);
    return Math.hypot(px - x, py - y);
  }
  let min = Infinity;
  let [ax, ay] = proyectar(line[0], lat0);
  for (let i = 1; i < line.length; i++) {
    const [bx, by] = proyectar(line[i], lat0);
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2));
    const d = Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
    if (d < min) min = d;
    ax = bx;
    ay = by;
  }
  return min;
}

export function isValidCoordinate(lat: number, lon: number): boolean {
  return (
    Number.isFinite(lat) && Number.isFinite(lon) &&
    Math.abs(lat) <= 90 && Math.abs(lon) <= 180 &&
    !(lat === 0 && lon === 0)
  );
}
