import { mkdtempSync, rmSync, writeFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import { GtfsDirectorySource } from './gtfs-directory.source';

describe('GtfsDirectorySource con varios directorios', () => {
  const root = mkdtempSync(join(tmpdir(), 'gtfs-'));
  const feed = (name: string, routeId: string) => {
    const dir = mkdtempSync(join(root, `${name}-`));
    writeFileSync(join(dir, 'routes.txt'), `route_id,route_type\n${routeId},3\n`);
    writeFileSync(join(dir, 'trips.txt'), `route_id,trip_id\n${routeId},${name}-viaje\n`);
    writeFileSync(join(dir, 'feed_info.txt'), `feed_version\n${name}\n`);
    return dir;
  };
  afterAll(() => rmSync(root, { recursive: true, force: true }));

  it('junta las rutas y conserva la version del primero', () => {
    const catalog = GtfsDirectorySource.load(`${feed('a', 'R1')}, ${feed('b', 'R2')}`);
    expect(catalog.summary).toMatchObject({ version: 'a', routes: 2, trips: 2 });
    expect(catalog.routeOfTrip('b-viaje')).toBe('R2');
  });

  it('falla si dos feeds repiten un id', () => {
    expect(() => GtfsDirectorySource.load(`${feed('c', 'R1')},${feed('d', 'R1')}`)).toThrow('route_id R1 repetido');
  });
});
