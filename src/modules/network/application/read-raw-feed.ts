import { ConflictError, NotFoundError } from '../../../shared/domain/domain-error';
import type { FeedVersion } from '../domain/entities/feed-version.entity';
import type { GtfsRow, RawFeed } from '../domain/entities/network-feed.entity';
import { TripStops } from '../domain/services/route-patterns';
import type { FeedVersionRepository } from './ports/feed-version.repository';
import type { GtfsArchive, GtfsArchiveSource } from './ports/gtfs-archive.port';

export async function requireVersion(
  versions: FeedVersionRepository,
  feedId: string,
  version: string,
): Promise<FeedVersion> {
  const found = await versions.find(feedId, version);
  if (!found) throw new NotFoundError('Esa version no esta registrada', { feedId, version });
  return found;
}

async function all(rows: AsyncIterable<GtfsRow>): Promise<GtfsRow[]> {
  const list: GtfsRow[] = [];
  for await (const row of rows) list.push(row);
  return list;
}

/** Lee del zip de una version solo lo que se guarda en la base. */
export async function readRawFeed(source: GtfsArchiveSource, version: FeedVersion): Promise<RawFeed> {
  const archive: GtfsArchive = await source.open(version.sourceUri);
  if (archive.checksum !== version.checksum) {
    throw new ConflictError('El zip cambio desde que se registro la version', {
      sourceUri: version.sourceUri,
      expected: version.checksum,
      actual: archive.checksum,
    });
  }
  const tripStops = new TripStops();
  for await (const r of archive.rows('stop_times.txt', ['trip_id', 'stop_id', 'stop_sequence'])) {
    tripStops.add(r.trip_id, r.stop_sequence, r.stop_id);
  }
  return {
    files: archive.files,
    agencies: await all(archive.rows('agency.txt', [
      'agency_id', 'agency_name', 'agency_url', 'agency_timezone', 'agency_lang', 'agency_phone',
    ])),
    routes: await all(archive.rows('routes.txt', [
      'route_id', 'agency_id', 'route_short_name', 'route_long_name', 'route_desc', 'route_type',
      'route_color', 'route_text_color', 'route_sort_order',
    ])),
    shapes: await all(archive.rows('shapes.txt', [
      'shape_id', 'shape_pt_lat', 'shape_pt_lon', 'shape_pt_sequence',
    ])),
    stops: await all(archive.rows('stops.txt', [
      'stop_id', 'stop_code', 'stop_name', 'stop_desc', 'stop_lat', 'stop_lon', 'location_type',
      'parent_station', 'wheelchair_boarding',
    ])),
    trips: await all(archive.rows('trips.txt', [
      'trip_id', 'route_id', 'direction_id', 'shape_id', 'trip_headsign', 'wheelchair_accessible',
    ])),
    tripStops,
  };
}
