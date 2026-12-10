import { Vehicle } from '../../domain/entities/vehicle.entity';

/** Puerto de salida: catalogo de la flota. Sin adaptador todavia (ver README.md). */
export interface VehicleRepository {
  findById(vehicleId: string): Promise<Vehicle | null>;
  /** Vehiculo homologado para una clave de fuente (vehicle_key de la telemetria). */
  findBySourceRef(sourceRef: string): Promise<Vehicle | null>;
  list(): Promise<Vehicle[]>;
}

export const VEHICLE_REPOSITORY = Symbol('VEHICLE_REPOSITORY');
