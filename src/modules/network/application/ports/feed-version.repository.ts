import type { FeedVersion, ValidationStatus } from '../../domain/entities/feed-version.entity';
import type { NetworkFeed } from '../../domain/entities/network-feed.entity';
import type { FeedSnapshot } from '../../domain/services/feed-diff';

export interface NewFeedVersion {
  feedId: string;
  version: string;
  sourceUri: string;
  checksum: string;
}

export interface FeedVersionRepository {
  find(feedId: string, version: string): Promise<FeedVersion | null>;
  findByChecksum(checksum: string): Promise<FeedVersion | null>;
  list(feedId?: string): Promise<FeedVersion[]>;
  add(version: NewFeedVersion): Promise<FeedVersion>;
  setSource(feedVersionId: string, sourceUri: string): Promise<void>;
  setValidation(feedVersionId: string, status: ValidationStatus): Promise<void>;

  /** Reemplaza lo preparado de ese feed. La red activa no cambia. */
  stage(version: FeedVersion, feed: NetworkFeed): Promise<void>;
  /** feed_version_id preparado de ese feed, o null. */
  stagedVersionId(feedId: string): Promise<string | null>;
  snapshot(feedId: string, from: 'active' | 'staged'): Promise<FeedSnapshot>;
  /** Ids preparados que ya usa otro feed activo, como "route:90210". */
  idsUsedByOtherFeeds(feedId: string): Promise<string[]>;
  /**
   * Publica la version preparada en una transaccion: todo o nada.
   * @throws ConflictError si lo preparado ya no es esa version
   */
  activate(version: FeedVersion, approvedBy: string): Promise<void>;
}

export const FEED_VERSION_REPOSITORY = Symbol('FEED_VERSION_REPOSITORY');
