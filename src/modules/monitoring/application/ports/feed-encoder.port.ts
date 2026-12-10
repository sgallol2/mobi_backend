import { GtfsRealtimeFeed } from '../../domain/services/vehicle-positions-feed';

/** Puerto de salida: serializa el feed GTFS-Realtime al formato binario del estandar. */
export interface FeedEncoder {
  encode(feed: GtfsRealtimeFeed): Uint8Array;
}

export const FEED_ENCODER = Symbol('FEED_ENCODER');
