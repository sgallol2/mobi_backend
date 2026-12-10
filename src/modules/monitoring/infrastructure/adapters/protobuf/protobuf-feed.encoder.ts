import { ProtoContracts } from '../../../../../shared/infrastructure/adapters/protobuf/proto-contracts';
import { FeedEncoder } from '../../../application/ports/feed-encoder.port';
import { GtfsRealtimeFeed } from '../../../domain/services/vehicle-positions-feed';

/** Codifica el feed con el FeedMessage de gtfs-realtime.proto (libs/contracts/proto). */
export class ProtobufFeedEncoder implements FeedEncoder {
  constructor(private readonly contracts: ProtoContracts) {}

  encode(feed: GtfsRealtimeFeed): Uint8Array {
    const type = this.contracts.feedMessage;
    const message = type.fromObject(feed);
    const err = type.verify(message);
    if (err) throw new Error(`FeedMessage invalido: ${err}`);
    return type.encode(message).finish();
  }
}
