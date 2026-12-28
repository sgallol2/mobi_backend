import { existsSync, readFileSync } from 'fs';
import { join } from 'path';
import { GtfsFeedSource } from '../../../application/ports/gtfs-feed-source.port';
import { NetworkCatalog } from '../../../domain/entities/network-catalog.entity';
import { parseCsv, readCsvColumns } from './csv-parser';

/**
 * Adaptador provisional: lee uno o varios GTFS descomprimidos de disco (routes, trips, shapes, stops,
 * stop_times, feed_info) y junta sus filas en un solo catalogo. Varios directorios van separados por
 * comas; la version del catalogo es la del primero. Se carga una vez al arrancar.
 */
export class GtfsDirectorySource implements GtfsFeedSource {
  private readonly catalog: NetworkCatalog | null;

  constructor(dirs: string | undefined) {
    this.catalog = dirs ? GtfsDirectorySource.load(dirs) : null;
  }

  static load(dirs: string): NetworkCatalog {
    const list = dirs.split(',').map((d) => d.trim()).filter(Boolean);
    const read = (dir: string, name: string, required = true) => {
      const p = join(dir, name);
      if (!existsSync(p)) {
        if (required) throw new Error(`Falta ${name} en ${dir}`);
        return [];
      }
      return parseCsv(readFileSync(p, 'utf8'));
    };
    /** Junta un archivo de todos los feeds; un id definido en dos feeds taparia al otro. */
    const merge = (name: string, required: boolean, id?: string) => {
      const owner = new Map<string, string>();
      return list.flatMap((dir) => {
        const rows = read(dir, name, required);
        if (id) {
          for (const row of rows) {
            const other = owner.get(row[id]);
            if (other !== undefined && other !== dir) {
              throw new Error(`${id} ${row[id]} repetido en ${other} y ${dir}`);
            }
            owner.set(row[id], dir);
          }
        }
        return rows;
      });
    };
    const info = read(list[0], 'feed_info.txt', false);
    return new NetworkCatalog(info[0]?.feed_version ?? '', {
      routes: merge('routes.txt', true, 'route_id'),
      trips: merge('trips.txt', true, 'trip_id'),
      shapes: merge('shapes.txt', false, 'shape_id'),
      stops: merge('stops.txt', false, 'stop_id'),
      stopTimes: GtfsDirectorySource.stopTimes(list),
    });
  }

  /** stop_times es el archivo grande: se entrega fila a fila y solo con lo que usa el catalogo. */
  private static *stopTimes(dirs: string[]): Generator<Record<string, string>> {
    for (const dir of dirs) {
      const p = join(dir, 'stop_times.txt');
      if (existsSync(p)) yield* readCsvColumns(p, ['trip_id', 'stop_id', 'stop_sequence']);
    }
  }

  current(): NetworkCatalog | null {
    return this.catalog;
  }
}
