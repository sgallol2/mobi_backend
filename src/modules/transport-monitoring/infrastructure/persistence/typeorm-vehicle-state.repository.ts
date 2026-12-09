import { Injectable } from '@nestjs/common';
import { InjectDataSource } from '@nestjs/typeorm';
import { DataSource, FindOptionsWhere } from 'typeorm';
import { BatchOutcome, StateUpdate, VehicleStateFilter, VehicleStateRepository } from '../../application/ports';
import { VehicleState } from '../../domain/vehicle-state';
import { MONITORING_SCHEMA, VehicleStateEntity } from './vehicle-state.entity';

const COLS = [
  'vehicle_key', 'source_id', 'source_vehicle_id', 'vehicle_id', 'label', 'wheelchair_accessible',
  'route_id', 'direction_id', 'trip_id', 'trip_start_date', 'trip_start_time', 'match_status',
  'match_confidence', 'shape_distance_m', 'lat', 'lon', 'bearing', 'speed_mps', 'event_ts',
  'ingest_ts', 'last_seen_at', 'freshness_status', 'source_mode', 'quality_flags', 'last_event_id',
  'gtfs_version',
] as const;

const UPSERT = `
  INSERT INTO ${MONITORING_SCHEMA}.vehicle_state (${COLS.join(', ')}, updated_at)
  VALUES (${COLS.map((_, i) => `$${i + 1}`).join(', ')}, now())
  ON CONFLICT (vehicle_key) DO UPDATE SET
    ${COLS.filter((c) => c !== 'vehicle_key').map((c) => `${c} = EXCLUDED.${c}`).join(',\n    ')},
    updated_at = now()
  -- Proteccion contra sobrescritura: un evento mas viejo que el guardado no cambia el estado.
  WHERE ${MONITORING_SCHEMA}.vehicle_state.event_ts < EXCLUDED.event_ts
  RETURNING vehicle_key`;

function params(s: VehicleState): unknown[] {
  return [
    s.vehicleKey, s.sourceId, s.sourceVehicleId, s.vehicleId, s.label, s.wheelchairAccessible,
    s.routeId, s.directionId, s.tripId, s.tripStartDate, s.tripStartTime, s.matchStatus,
    s.matchConfidence, s.shapeDistanceM, s.lat, s.lon, s.bearing, s.speedMps, s.eventTs,
    s.ingestTs, s.lastSeenAt, s.freshnessStatus, s.sourceMode, s.qualityFlags, s.lastEventId,
    s.gtfsVersion,
  ];
}

export function toDomain(e: VehicleStateEntity): VehicleState {
  return {
    vehicleKey: e.vehicleKey,
    sourceId: e.sourceId,
    sourceVehicleId: e.sourceVehicleId,
    vehicleId: e.vehicleId,
    label: e.label,
    wheelchairAccessible: e.wheelchairAccessible as VehicleState['wheelchairAccessible'],
    routeId: e.routeId,
    directionId: e.directionId,
    tripId: e.tripId,
    tripStartDate: e.tripStartDate,
    tripStartTime: e.tripStartTime,
    matchStatus: e.matchStatus as VehicleState['matchStatus'],
    matchConfidence: e.matchConfidence,
    shapeDistanceM: e.shapeDistanceM,
    lat: e.lat,
    lon: e.lon,
    bearing: e.bearing,
    speedMps: e.speedMps,
    eventTs: e.eventTs,
    ingestTs: e.ingestTs,
    lastSeenAt: e.lastSeenAt,
    freshnessStatus: e.freshnessStatus as VehicleState['freshnessStatus'],
    sourceMode: e.sourceMode as VehicleState['sourceMode'],
    qualityFlags: e.qualityFlags ?? [],
    lastEventId: e.lastEventId,
    gtfsVersion: e.gtfsVersion,
  };
}

@Injectable()
export class TypeOrmVehicleStateRepository implements VehicleStateRepository {
  constructor(@InjectDataSource() private readonly ds: DataSource) {}

  async applyBatch(updates: StateUpdate[]): Promise<BatchOutcome> {
    return this.ds.transaction(async (m) => {
      // 1. Idempotencia: solo siguen los event_id que no se habian procesado.
      const inserted: { event_id: string }[] = await m.query(
        `INSERT INTO ${MONITORING_SCHEMA}.processed_event (event_id, topic, processed_at)
         SELECT e, t, now() FROM unnest($1::uuid[], $2::varchar[]) AS x(e, t)
         ON CONFLICT (event_id) DO NOTHING
         RETURNING event_id`,
        [updates.map((u) => u.event.eventId), updates.map((u) => u.event.topic)],
      );
      const nuevos = new Set(inserted.map((r) => r.event_id));
      const outcome: BatchOutcome = { applied: 0, duplicates: 0, stale: 0 };
      const vistos = new Set<string>();
      // 2. Estado: en orden de llegada al lote (ya ordenado por event_ts en el caso de uso).
      for (const u of updates) {
        const id = u.event.eventId;
        if (!nuevos.has(id) || vistos.has(id)) {
          outcome.duplicates++;
          continue;
        }
        vistos.add(id);
        const rows: unknown[] = await m.query(UPSERT, params(u.state));
        if (rows.length) outcome.applied++;
        else outcome.stale++;
      }
      return outcome;
    });
  }

  async list(filter: VehicleStateFilter): Promise<VehicleState[]> {
    const where: FindOptionsWhere<VehicleStateEntity> = {};
    if (filter.routeId) where.routeId = filter.routeId;
    if (filter.matchStatus) where.matchStatus = filter.matchStatus;
    const rows = await this.ds.getRepository(VehicleStateEntity).find({ where, order: { vehicleKey: 'ASC' } });
    return rows.map(toDomain);
  }

  async get(vehicleKey: string): Promise<VehicleState | null> {
    const e = await this.ds.getRepository(VehicleStateEntity).findOneBy({ vehicleKey });
    return e ? toDomain(e) : null;
  }
}
