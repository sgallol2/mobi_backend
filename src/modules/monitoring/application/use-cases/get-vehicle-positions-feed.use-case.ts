import { Inject, Injectable } from '@nestjs/common';
import { isPublishableInFeed } from '../../domain/entities/vehicle-state.entity';
import { buildVehiclePositionsFeed, GtfsRealtimeFeed } from '../../domain/services/vehicle-positions-feed';
import { FEED_ENCODER, FeedEncoder } from '../ports/feed-encoder.port';
import { ListVehicleStatesUseCase } from './list-vehicle-states.use-case';

/** Feed GTFS-Realtime de posiciones: vehiculos con ruta del GTFS que no estan OFFLINE. */
@Injectable()
export class GetVehiclePositionsFeedUseCase {
  constructor(
    private readonly listVehicleStates: ListVehicleStatesUseCase,
    @Inject(FEED_ENCODER) private readonly encoder: FeedEncoder,
  ) {}

  execute(format: 'json', now?: Date): Promise<GtfsRealtimeFeed>;
  execute(format: 'protobuf', now?: Date): Promise<Uint8Array>;
  async execute(format: 'json' | 'protobuf', now: Date = new Date()): Promise<GtfsRealtimeFeed | Uint8Array> {
    const states = (await this.listVehicleStates.execute({}, now)).filter(isPublishableInFeed);
    const feed = buildVehiclePositionsFeed(states, now);
    return format === 'protobuf' ? this.encoder.encode(feed) : feed;
  }
}
