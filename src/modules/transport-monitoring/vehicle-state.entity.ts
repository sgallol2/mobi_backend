import { Column, Entity, PrimaryColumn } from 'typeorm';

/** Esquema propio del contexto: ningun otro modulo lee ni escribe estas tablas. */
export const MONITORING_SCHEMA = 'transport_monitoring';


@Entity({ name: 'vehicle_state', schema: MONITORING_SCHEMA })
export class VehicleStateEntity {
  @PrimaryColumn({ name: 'vehicle_key', type: 'varchar', length: 128 })
  vehicleKey: string;

  @Column({ name: 'source_id', type: 'varchar', length: 64 })
  sourceId: string;

  @Column({ name: 'source_vehicle_id', type: 'varchar', length: 64 })
  sourceVehicleId: string;

  @Column({ name: 'vehicle_id', type: 'varchar', length: 64, nullable: true })
  vehicleId: string | null;

  @Column({ type: 'varchar', length: 64, nullable: true })
  label: string | null;

  @Column({ name: 'wheelchair_accessible', type: 'varchar', length: 32 })
  wheelchairAccessible: string;

  @Column({ name: 'route_id', type: 'varchar', length: 64, nullable: true })
  routeId: string | null;

  @Column({ name: 'direction_id', type: 'smallint', nullable: true })
  directionId: number | null;

  @Column({ name: 'trip_id', type: 'varchar', length: 128, nullable: true })
  tripId: string | null;

  @Column({ name: 'trip_start_date', type: 'varchar', length: 8, nullable: true })
  tripStartDate: string | null;

  @Column({ name: 'trip_start_time', type: 'varchar', length: 8, nullable: true })
  tripStartTime: string | null;

  @Column({ name: 'match_status', type: 'varchar', length: 16 })
  matchStatus: string;

  @Column({ name: 'match_confidence', type: 'double precision' })
  matchConfidence: number;

  @Column({ name: 'shape_distance_m', type: 'double precision', nullable: true })
  shapeDistanceM: number | null;

  @Column({ type: 'double precision' })
  lat: number;

  @Column({ type: 'double precision' })
  lon: number;

  @Column({ type: 'double precision', nullable: true })
  bearing: number | null;

  @Column({ name: 'speed_mps', type: 'double precision', nullable: true })
  speedMps: number | null;

  @Column({ name: 'occupancy_status', type: 'varchar', length: 32, nullable: true })
  occupancyStatus: string | null;

  @Column({ name: 'event_ts', type: 'timestamptz' })
  eventTs: Date;

  @Column({ name: 'ingest_ts', type: 'timestamptz', nullable: true })
  ingestTs: Date | null;

  @Column({ name: 'last_seen_at', type: 'timestamptz' })
  lastSeenAt: Date;

  @Column({ name: 'freshness_status', type: 'varchar', length: 16 })
  freshnessStatus: string;

  @Column({ name: 'source_mode', type: 'varchar', length: 16 })
  sourceMode: string;

  @Column({ name: 'quality_flags', type: 'text', array: true })
  qualityFlags: string[];

  @Column({ name: 'last_event_id', type: 'uuid' })
  lastEventId: string;

  @Column({ name: 'gtfs_version', type: 'varchar', length: 64, nullable: true })
  gtfsVersion: string | null;

  @Column({ name: 'updated_at', type: 'timestamptz' })
  updatedAt: Date;
}

@Entity({ name: 'processed_event', schema: MONITORING_SCHEMA })
export class ProcessedEventEntity {
  @PrimaryColumn({ name: 'event_id', type: 'uuid' })
  eventId: string;

  @Column({ type: 'varchar', length: 128 })
  topic: string;

  @Column({ name: 'processed_at', type: 'timestamptz' })
  processedAt: Date;
}

