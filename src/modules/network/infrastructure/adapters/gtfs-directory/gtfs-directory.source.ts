import { existsSync, readFileSync } from 'fs';
import { join } from 'path';
import { GtfsFeedSource } from '../../../application/ports/gtfs-feed-source.port';
import { NetworkCatalog } from '../../../domain/entities/network-catalog.entity';
import { parseCsv } from './csv-parser';

/**
 * Adaptador provisional: lee un GTFS descomprimido de disco (routes, trips, shapes, stops, stop_times, feed_info),
 * el que genera ingestion/tools/gtfs_alimentadoras. Se carga una vez al arrancar.
 */
export class GtfsDirectorySource implements GtfsFeedSource {
  private readonly catalog: NetworkCatalog | null;

  constructor(dir: string | undefined) {
    this.catalog = dir ? GtfsDirectorySource.load(dir) : null;
  }

  static load(dir: string): NetworkCatalog {
    const read = (name: string, required = true) => {
      const p = join(dir, name);
      if (!existsSync(p)) {
        if (required) throw new Error(`Falta ${name} en ${dir}`);
        return [];
      }
      return parseCsv(readFileSync(p, 'utf8'));
    };
    const info = read('feed_info.txt', false);
    return new NetworkCatalog(info[0]?.feed_version ?? '', {
      routes: read('routes.txt'),
      trips: read('trips.txt'),
      shapes: read('shapes.txt', false),
      stops: read('stops.txt', false),
      stopTimes: read('stop_times.txt', false),
    });
  }

  current(): NetworkCatalog | null {
    return this.catalog;
  }
}
