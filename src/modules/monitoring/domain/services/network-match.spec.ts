import * as geoPoint from '../../../../shared/domain/value-objects/geo-point.vo';
import { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import { NetworkSnapshot } from '../value-objects/network-snapshot.vo';
import { matchToNetwork } from './network-match';

// Trazado recto de ~1.1 km hacia el norte sobre la longitud -75.55.
const SHAPE: LatLon[] = [[6.28, -75.55], [6.29, -75.55]];
const METERS_PER_DEGREE_LON = 110_574; // aprox. a la latitud de Medellin

const catalog: NetworkSnapshot = new Map([['90210', {
  version: 'v1',
  shapes: new Map([['S', SHAPE]]),
  trips: new Map<string, string | null>([['90210_CIRCULAR', 'S'], ['SIN_TRAZADO', null]]),
}]]);

const at = (metersEast: number) => ({ lat: 6.285, lon: -75.55 + metersEast / METERS_PER_DEGREE_LON });

describe('matchToNetwork', () => {
  it('MATCHED: ruta y viaje existen y el bus esta sobre el trazado', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: '90210_CIRCULAR', ...at(10) }, catalog, 50);
    expect(m.status).toBe('MATCHED');
    expect(m.tripId).toBe('90210_CIRCULAR');
    expect(m.confidence).toBeGreaterThan(0.85);
    expect(m.flags).toEqual([]);
  });

  it('ROUTE_ONLY con OFF_SHAPE: el bus se salio del recorrido oficial', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: '90210_CIRCULAR', ...at(300) }, catalog, 50);
    expect(m.status).toBe('ROUTE_ONLY');
    expect(m.routeId).toBe('90210');
    expect(m.tripId).toBeNull();
    expect(m.flags).toContain('OFF_SHAPE');
    expect(m.shapeDistanceM).toBeGreaterThan(290);
  });

  it('ROUTE_ONLY con TRIP_NOT_IN_GTFS: el viaje no existe pero la ruta si', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: 'OTRO', ...at(5) }, catalog, 50);
    expect(m.status).toBe('ROUTE_ONLY');
    expect(m.flags).toEqual(['TRIP_NOT_IN_GTFS']);
    expect(m.confidence).toBe(0.6); // sobre el trazado de la ruta
  });

  it('sin viaje reconocido mide una sola vez cada trazado, no una por viaje', () => {
    // Trazado paralelo, unos 500 m al oriente (p. ej. el otro sentido).
    const other: LatLon[] = [[6.28, -75.545], [6.29, -75.545]];
    const net: NetworkSnapshot = new Map([['R', {
      version: 'v1',
      shapes: new Map([['A', SHAPE], ['B', other]]),
      trips: new Map([['a1', 'A'], ['a2', 'A'], ['b1', 'B'], ['a3', 'A'], ['b2', 'B']]),
    }]]);
    const distance = jest.spyOn(geoPoint, 'distanceToPolylineM');

    const m = matchToNetwork({ routeId: 'R', tripId: null, ...at(520) }, net, 50);

    expect(distance).toHaveBeenCalledTimes(2);
    expect(m.status).toBe('ROUTE_ONLY');
    expect(m.shapeDistanceM).toBeLessThan(50); // gana el segundo trazado
    distance.mockRestore();
  });

  it('UNMATCHED: sin ruta o ruta desconocida', () => {
    expect(matchToNetwork({ routeId: null, tripId: null, ...at(0) }, catalog, 50).status).toBe('UNMATCHED');
    const m = matchToNetwork({ routeId: '999', tripId: null, ...at(0) }, catalog, 50);
    expect(m.status).toBe('UNMATCHED');
    expect(m.flags).toEqual(['ROUTE_NOT_IN_GTFS']);
  });

  it('ROUTE_ONLY sin distancia: el viaje existe, pero no tiene trazado', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: 'SIN_TRAZADO', ...at(0) }, catalog, 50);
    expect(m).toMatchObject({ status: 'ROUTE_ONLY', shapeDistanceM: null, confidence: 0.3, flags: [] });
  });

  it('con viaje compara solo su trazado; sin viaje, el mas cercano de la ruta', () => {
    const far: LatLon[] = [[6.28, -75.54], [6.29, -75.54]];
    const net: NetworkSnapshot = new Map([['R', {
      version: 'v1',
      shapes: new Map([['LEJOS', far], ['CERCA', SHAPE]]),
      trips: new Map([['T1', 'LEJOS'], ['T2', 'CERCA']]),
    }]]);
    expect(matchToNetwork({ routeId: 'R', tripId: 'T1', ...at(5) }, net, 50).flags).toEqual(['OFF_SHAPE']);
    expect(matchToNetwork({ routeId: 'R', tripId: null, ...at(5) }, net, 50)).toMatchObject({ confidence: 0.6, flags: [] });
  });

  it('sin catalogo de la red todo queda UNMATCHED', () => {
    expect(matchToNetwork({ routeId: '90210', tripId: null, ...at(0) }, null, 50).status).toBe('UNMATCHED');
  });
});
