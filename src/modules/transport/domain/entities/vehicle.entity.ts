/** Accesibilidad declarada del vehiculo (mismos valores que GTFS-Realtime). */
export type WheelchairAccessible = 'NO_VALUE' | 'UNKNOWN' | 'WHEELCHAIR_ACCESSIBLE' | 'WHEELCHAIR_INACCESSIBLE';

/**
 * Vehiculo de la flota. Identidad propia (vehicleId), independiente de como lo nombra cada
 * fuente de telemetria: la homologacion fuente -> vehiculo vive en sourceRefs.
 */
export interface Vehicle {
  readonly vehicleId: string;
  readonly licensePlate: string;
  readonly wheelchairAccessible: WheelchairAccessible;
  /** Claves con que lo reportan las fuentes de telemetria, p. ej. "secretaria_aranjuez:6522". */
  readonly sourceRefs: readonly string[];
}
