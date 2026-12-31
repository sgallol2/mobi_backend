import { Injectable } from '@nestjs/common';
import { DataSource } from 'typeorm';
import { JourneyRepository, SavedJourney } from '../../../application/ports/journey.repository';
import { NewJourney } from '../../../domain/entities/journey.entity';

/** Formato de itinerary.detail (un ReviewedItinerary). Sube si cambia su forma. */
export const DETAIL_VERSION = 1;

/** Espacio de nombres del candado de transaccion de PostgreSQL para la expiracion. */
const EXPIRY_LOCK_NAMESPACE = 1003;

@Injectable()
export class PostgresJourneyRepository implements JourneyRepository {
  constructor(private readonly dataSource: DataSource) {}

  savePlanned(journey: NewJourney): Promise<SavedJourney> {
    const { userId, origin, destination, requestedTime, gtfsVersions, constraints: c, itineraries } = journey;
    return this.dataSource.transaction(async (m) => {
      // ST_MakePoint recibe (longitud, latitud); LatLon es [latitud, longitud].
      const [{ journey_id: journeyId }] = await m.query(
        `INSERT INTO journeys.journey
           (user_id, origin_geom, destination_geom, requested_time, engine_id, gtfs_versions)
         VALUES ($1, ST_SetSRID(ST_MakePoint($2, $3), 4326), ST_SetSRID(ST_MakePoint($4, $5), 4326), $6, 'OTP', $7)
         RETURNING journey_id`,
        [userId, origin[1], origin[0], destination[1], destination[0], requestedTime, JSON.stringify(gtfsVersions)],
      );
      await m.query(
        `INSERT INTO journeys.journey_constraint_snapshot
           (journey_id, profile_applied, step_free_required, max_slope_pct, max_walk_m, transfer_time_factor)
         VALUES ($1, $2, $3, $4, $5, $6)`,
        [journeyId, c.profileApplied, c.stepFreeRequired, c.maxSlopePct, c.maxWalkM, c.transferTimeFactor],
      );

      const itineraryIds: string[] = [];
      for (const [index, it] of itineraries.entries()) {
        const [row] = await m.query(
          `INSERT INTO journeys.itinerary
             (journey_id, rank, planned_start, planned_end, duration_s, walk_distance_m, transfers, detail, detail_version)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
           RETURNING itinerary_id`,
          [
            journeyId,
            index + 1,
            it.start,
            it.end,
            Math.round(it.durationS),
            Math.round(it.walkDistanceM),
            it.transfers,
            JSON.stringify(it),
            DETAIL_VERSION,
          ],
        );
        itineraryIds.push(row.itinerary_id);
      }
      return { journeyId, itineraryIds };
    });
  }

  expirePlanned(cutoff: Date, limit: number): Promise<number> {
    return this.dataSource.transaction(async (m) => {
      const [{ locked }] = await m.query('SELECT pg_try_advisory_xact_lock($1, 1) AS locked', [EXPIRY_LOCK_NAMESPACE]);
      if (!locked) return 0;
      // SKIP LOCKED: un viaje que se este iniciando en este momento no se toca.
      const due: { journey_id: string }[] = await m.query(
        `SELECT journey_id FROM journeys.journey
         WHERE status = 'PLANNED' AND GREATEST(created_at, requested_time) < $1
         LIMIT $2 FOR UPDATE SKIP LOCKED`,
        [cutoff, limit],
      );
      if (!due.length) return 0;
      const ids = due.map((r) => r.journey_id);
      await m.query(
        `UPDATE journeys.journey
         SET status = 'EXPIRED', origin_geom = NULL, origin_label = NULL, destination_geom = NULL,
             destination_label = NULL, ended_at = now(), updated_at = now()
         WHERE journey_id = ANY($1::uuid[])`,
        [ids],
      );
      await m.query('UPDATE journeys.itinerary SET detail = NULL WHERE journey_id = ANY($1::uuid[])', [ids]);
      await m.query('DELETE FROM journeys.journey_constraint_snapshot WHERE journey_id = ANY($1::uuid[])', [ids]);
      return ids.length;
    });
  }
}
