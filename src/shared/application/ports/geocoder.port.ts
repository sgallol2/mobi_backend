import type { LatLon } from '../../domain/value-objects/geo-point.vo';
import type { Place } from '../../domain/value-objects/place.vo';

export interface SearchOptions {
  /** Punto para priorizar resultados cercanos. */
  near?: LatLon;
  limit: number;
}

/**
 * Geocodificacion (nombre <-> coordenadas). La usa cualquier modulo que la necesite; cada uno
 * conecta el adaptador en su <modulo>.module.ts. Lanza UnavailableError si el proveedor no responde.
 */
export interface Geocoder {
  /** Sugerencias para un texto, posiblemente incompleto, dentro del area de servicio. */
  search(text: string, options: SearchOptions): Promise<Place[]>;
  /** Lugar mas cercano a un punto, o null si no hay ninguno cerca. */
  reverse(point: LatLon): Promise<Place | null>;
}

export const GEOCODER = Symbol('GEOCODER');
