import { Injectable } from '@nestjs/common';
import { InjectDataSource } from '@nestjs/typeorm';
import { DataSource, FindOptionsWhere } from 'typeorm';
import {
  BatchOutcome,
  StateUpdate,
  VehicleStateFilter,
  VehicleStateRepository,
} from '../../../application/ports/vehicle-state.repository';
import { VehicleState } from '../../../domain/entities/vehicle-state.entity';
import { toUpsertParams, toVehicleState, VEHICLE_STATE_COLUMNS as COLS } from './vehicle-state.mapper';
import { MONITORING_SCHEMA, VehicleStateOrmEntity } from './vehicle-state.orm-entity';

const UPSERT = `
  INSERT INTO ${MONITORING_SCHEMA}.vehicle_state (${COLS.join(', ')}, updated_at)
  VALUES (${COLS.map((_, i) => `$${i + 1}`).join(', ')}, now())
  ON CONFLICT (vehicle_key) DO UPDATE SET
    ${COLS.filter((c) => c !== 'vehicle_key').map((c) => `${c} = EXCLUDED.${c}`).join(',\n    ')},
    updated_at = now()
  -- Proteccion contra sobrescritura: un evento mas viejo que el guardado no cambia el estado.
  WHERE ${MONITORING_SCHEMA}.vehicle_state.event_ts < EXCLUDED.event_ts
  RETURNING vehicle_key`;

/** Filas por sentencia de la purga: evita una transaccion larga mientras se procesa telemetria. */
const PURGE_CHUNK = 10_000;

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
      const fresh = new Set(inserted.map((r) => r.event_id));
      const outcome: BatchOutcome = { applied: 0, duplicates: 0, stale: 0 };
      const seen = new Set<string>();
      // 2. Estado: en orden de llegada al lote (ya ordenado por event_ts en el caso de uso).
      for (const u of updates) {
        const id = u.event.eventId;
        if (!fresh.has(id) || seen.has(id)) {
          outcome.duplicates++;
          continue;
        }
        seen.add(id);
        const rows: unknown[] = await m.query(UPSERT, toUpsertParams(u.state));
        if (rows.length) outcome.applied++;
        else outcome.stale++;
      }
      return outcome;
    });
  }

  async list(filter: VehicleStateFilter): Promise<VehicleState[]> {
    const where: FindOptionsWhere<VehicleStateOrmEntity> = {};
    if (filter.routeId) where.routeId = filter.routeId;
    if (filter.matchStatus) where.matchStatus = filter.matchStatus;
    const rows = await this.ds.getRepository(VehicleStateOrmEntity).find({ where, order: { vehicleKey: 'ASC' } });
    return rows.map(toVehicleState);
  }

  async get(vehicleKey: string): Promise<VehicleState | null> {
    const e = await this.ds.getRepository(VehicleStateOrmEntity).findOneBy({ vehicleKey });
    return e ? toVehicleState(e) : null;
  }

  async purgeProcessedEvents(before: Date): Promise<number> {
    let total = 0;
    for (;;) {
      // En un DELETE, TypeORM devuelve [filas, cantidad].
      const [, deleted]: [unknown[], number] = await this.ds.query(
        `DELETE FROM ${MONITORING_SCHEMA}.processed_event WHERE event_id IN (
           SELECT event_id FROM ${MONITORING_SCHEMA}.processed_event WHERE processed_at < $1
            ORDER BY processed_at LIMIT ${PURGE_CHUNK})`,
        [before],
      );
      total += deleted;
      if (deleted < PURGE_CHUNK) return total;
    }
  }
}
