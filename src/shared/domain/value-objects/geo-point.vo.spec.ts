import { distanceToPolylineM, isValidCoordinate, LatLon } from './geo-point.vo';

// Trazado recto de ~1.1 km hacia el norte sobre la longitud -75.55.
const LINE: LatLon[] = [[6.28, -75.55], [6.29, -75.55]];
const METERS_PER_DEGREE_LON = 110_574; // aprox. a la latitud de Medellin

describe('distanceToPolylineM', () => {
  it('mide la distancia perpendicular al segmento', () => {
    const d = distanceToPolylineM([6.285, -75.55 + 30 / METERS_PER_DEGREE_LON], LINE);
    expect(d).toBeGreaterThan(29);
    expect(d).toBeLessThan(31);
  });

  it('fuera de los extremos mide al vertice mas cercano', () => {
    expect(distanceToPolylineM([6.2701, -75.55], LINE)).toBeGreaterThan(1000);
  });

  it('una linea vacia esta infinitamente lejos', () => {
    expect(distanceToPolylineM([6.28, -75.55], [])).toBe(Infinity);
  });
});

describe('isValidCoordinate', () => {
  it('rechaza (0,0) y valores fuera de rango', () => {
    expect(isValidCoordinate(0, 0)).toBe(false);
    expect(isValidCoordinate(91, 0)).toBe(false);
    expect(isValidCoordinate(Number.NaN, -75.55)).toBe(false);
    expect(isValidCoordinate(6.28, -75.55)).toBe(true);
  });
});
