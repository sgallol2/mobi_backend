import { mkdtempSync, rmSync, writeFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import { INestApplicationContext } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import { DataSource } from 'typeorm';
import { InitNetwork1765500000000 } from '../src/database/migrations/1765500000000-InitNetwork';
import { NetworkStaging1765600000000 } from '../src/database/migrations/1765600000000-NetworkStaging';
import { NetworkGtfsModule } from '../src/cli/network-gtfs.module';
import { NetworkGtfsCli } from '../src/modules/network/presentation/cli/network-gtfs.cli';
import { PostgresNetworkRepository } from '../src/modules/network/infrastructure/adapters/postgres/postgres-network.repository';
import { gtfs, zip } from './helpers/gtfs-zip';

/** Carga del GTFS contra PostGIS, en una base propia que la prueba crea y borra. */
describe('network:gtfs (e2e)', () => {
  const adminUrl = process.env.DATABASE_URL!;
  const database = `network_gtfs_test_${process.pid}`;
  const dir = mkdtempSync(join(tmpdir(), 'mobi-gtfs-'));
  let admin: DataSource;
  let app: INestApplicationContext | undefined;
  let ds: DataSource;

  const cli = async (command: string) => {
    const { exitCode, output } = await app!.get(NetworkGtfsCli).run(command.split(' '));
    return { exitCode, ...output } as Record<string, any>;
  };
  const save = (name: string, files: Record<string, string>): string => {
    const path = join(dir, name).replace(/\\/g, '/');
    writeFileSync(path, zip(files));
    return path;
  };
  const count = async (table: string): Promise<number> => (await ds.query(`SELECT count(*)::int AS n FROM ${table}`))[0].n;
  /** Registra, valida y prepara. */
  async function prepare(feed: string, version: string, files: Record<string, string>) {
    await cli(`registrar --feed ${feed} --zip ${save(`${version}.zip`, files)}`);
    await cli(`validar --feed ${feed} --version ${version}`);
    return cli(`preparar --feed ${feed} --version ${version}`);
  }
  const publish = (feed: string, version: string) => cli(`activar --feed ${feed} --version ${version} --aprobado-por prueba`);

  beforeAll(async () => {
    admin = await new DataSource({ type: 'postgres', url: adminUrl }).initialize();
    await admin.query(`CREATE DATABASE ${database}`);
    const url = new URL(adminUrl);
    url.pathname = `/${database}`;
    process.env.DATABASE_URL = url.toString();
    app = await NestFactory.createApplicationContext(NetworkGtfsModule, { logger: false, abortOnError: false });
    ds = app.get(DataSource);
    const migrations = [InitNetwork1765500000000, NetworkStaging1765600000000];
    const mig = await new DataSource({ type: 'postgres', url: url.toString(), migrations }).initialize();
    await mig.runMigrations();
    await mig.undoLastMigration();
    await mig.runMigrations();
    await mig.destroy();
  });

  afterAll(async () => {
    await app?.close();
    process.env.DATABASE_URL = adminUrl;
    await admin.query(`DROP DATABASE IF EXISTS ${database}`);
    await admin.destroy();
    rmSync(dir, { recursive: true, force: true });
  });

  beforeEach(async () => {
    await ds.query(`TRUNCATE network.feed_version, network.agency, network.route, network.shape, network.stop,
      network_staging.staged_feed, network_staging.agency, network_staging.route, network_staging.shape,
      network_staging.stop, network_staging.route_pattern, network_staging.trip CASCADE`);
  });

  it('los cinco pasos publican la version', async () => {
    const path = save('v1.zip', gtfs('v1'));
    expect(await cli(`registrar --feed metro --zip ${path}`)).toMatchObject({ exitCode: 0, created: true, version: 'v1', isActive: false });
    expect(await cli('validar --feed metro --version v1')).toMatchObject({ exitCode: 0, status: 'PASSED' });
    expect(await cli('preparar --feed metro --version v1')).toMatchObject({
      exitCode: 0, staged: { agencies: 1, routes: 1, shapes: 1, stops: 3, patterns: 1, trips: 2 },
    });
    expect(await count('network.route')).toBe(0);
    expect(await cli('comparar --feed metro --version v1')).toMatchObject({ exitCode: 0, activeVersion: null, routes: { added: { total: 1 } } });
    expect(await publish('metro', 'v1')).toMatchObject({ exitCode: 0, activated: true });

    expect(await ds.query('SELECT route_long_name, route_color FROM network.route')).toEqual([
      { route_long_name: 'Parque, Estación', route_color: '00AA00' },
    ]);
    // Longitud primero y puntos en orden, aunque el archivo los traiga al reves.
    expect(await ds.query('SELECT ST_AsText(geom) AS g FROM network.shape')).toEqual([{ g: 'LINESTRING(-75.58 6.24,-75.57 6.25)' }]);
    expect(await ds.query('SELECT stop_id FROM network.route_pattern_stop ORDER BY stop_sequence')).toEqual([{ stop_id: 'P1' }, { stop_id: 'P2' }]);
    expect(await count('network.trip')).toBe(2);
    expect(await count('network_staging.trip')).toBe(0);
    expect((await cli('estado')).versions).toMatchObject([{ version: 'v1', isActive: true, publishedBy: 'prueba' }]);
  });

  it('repetir cualquier paso no duplica ni falla', async () => {
    await prepare('metro', 'v1', gtfs('v1'));
    expect(await prepare('metro', 'v1', gtfs('v1'))).toMatchObject({ exitCode: 0 });
    expect(await publish('metro', 'v1')).toMatchObject({ activated: true });
    expect(await publish('metro', 'v1')).toMatchObject({ exitCode: 0, activated: false });
    expect(await count('network.feed_version')).toBe(1);
    expect(await count('network.trip')).toBe(2);
  });

  it('una version nueva muestra sus cambios y reemplaza solo su feed', async () => {
    await prepare('metro', 'v1', gtfs('v1'));
    await publish('metro', 'v1');
    await prepare('buses', 'b1', gtfs('b1', 'B-'));
    await publish('buses', 'b1');

    const next = gtfs('v2');
    next['stops.txt'] = next['stops.txt'].replace('P2,Dos,6.25', 'P2,Dos,6.26');
    next['shapes.txt'] = next['shapes.txt'].replace('6.25', '6.26');
    next['trips.txt'] += 'R1,L,T3,S1,0\n';
    next['stop_times.txt'] += 'T3,7:00:00,7:00:00,P1,1\nT3,7:09:00,7:09:00,P2,2\n';
    await prepare('metro', 'v2', next);
    expect(await cli('comparar --feed metro --version v2')).toMatchObject({
      activeVersion: 'v1',
      routes: { added: { total: 0 }, removed: { total: 0 }, changed: { items: [{ id: 'R1', aspects: ['recorrido'] }] } },
      stops: { changed: { total: 1, items: [{ id: 'P2', aspects: ['posicion'] }] } },
      trips: { added: 1, removed: 0 },
    });
    await publish('metro', 'v2');
    expect(await ds.query('SELECT feed_id, count(*)::int AS n FROM network.trip GROUP BY 1 ORDER BY 1')).toEqual([
      { feed_id: 'buses', n: 2 }, { feed_id: 'metro', n: 3 },
    ]);

    // Volver a una version anterior usa los mismos pasos.
    await cli('preparar --feed metro --version v1');
    expect(await publish('metro', 'v1')).toMatchObject({ activated: true });
    expect(await count("network.trip WHERE feed_id = 'metro'")).toBe(2);
  });

  it('preparar de nuevo la misma red no muestra cambios', async () => {
    await prepare('metro', 'v1', gtfs('v1'));
    await publish('metro', 'v1');
    await prepare('metro', 'v2', gtfs('v2'));
    const none = { added: { total: 0 }, removed: { total: 0 }, changed: { total: 0 } };
    expect(await cli('comparar --feed metro --version v2')).toMatchObject({ routes: none, stops: none, trips: { added: 0, removed: 0 } });
  });

  it('el mapa lee la version activa de cada feed', async () => {
    const network = new PostgresNetworkRepository(ds);
    expect(await network.activeFeeds()).toEqual([]);
    expect(await network.listRouteMaps()).toEqual([]);
    await prepare('metro', 'v1', gtfs('v1'));
    expect(await network.findRouteMap('R1')).toBeNull(); // preparada, sin activar
    await publish('metro', 'v1');

    // Un viaje corto que empieza en la segunda parada no cambia el orden del recorrido completo.
    const buses = gtfs('b1', 'B-');
    buses['trips.txt'] = buses['trips.txt'].replace('\n', '\nB-R1,L,B-T0,B-S1,0\n');
    buses['stops.txt'] += 'B-P3,Tres,6.26,-75.56,,\n';
    buses['stop_times.txt'] += 'B-T0,4:00:00,4:00:00,B-P2,1\nB-T0,4:09:00,4:09:00,B-P3,2\nB-T1,5:20:00,5:20:00,B-P3,3\n';
    await prepare('buses', 'b1', buses);
    await publish('buses', 'b1');

    expect(await network.activeFeeds()).toEqual([{ feedId: 'buses', version: 'b1' }, { feedId: 'metro', version: 'v1' }]);
    expect((await network.listRoutes()).map((r) => r.routeId)).toEqual(['B-R1', 'R1']);
    expect(await network.findRouteMap('R1')).toEqual({
      version: 'v1',
      route: { routeId: 'R1', shortName: '1', longName: 'Parque, Estación', type: 3, color: '00AA00', textColor: null },
      shapes: [{ shapeId: 'S1', points: [[6.24, -75.58], [6.25, -75.57]] }],
      stops: [
        { stopId: 'P1', code: null, name: 'Uno', desc: null, lat: 6.24, lon: -75.58, wheelchairBoarding: 'UNKNOWN' },
        { stopId: 'P2', code: null, name: 'Dos', desc: null, lat: 6.25, lon: -75.57, wheelchairBoarding: 'UNKNOWN' },
      ],
    });
    const all = await network.listRouteMaps();
    expect(all.map((m) => [m.route.routeId, m.version, m.stops.map((s) => s.stopId)])).toEqual([
      ['B-R1', 'b1', ['B-P1', 'B-P2', 'B-P3']],
      ['R1', 'v1', ['P1', 'P2']],
    ]);
    expect(all[1]).toEqual(await network.findRouteMap('R1'));
    expect(await network.findRouteMap('no-existe')).toBeNull();

    // Lo que usa monitoring: solo las rutas pedidas, con el trazado de cada viaje.
    expect(await network.findRouteLines(['R1', 'no-existe'])).toEqual([{
      routeId: 'R1', feedId: 'metro', version: 'v1',
      shapes: new Map([['S1', [[6.24, -75.58], [6.25, -75.57]]]]),
      trips: new Map([['T1', 'S1'], ['T2', 'S1']]),
    }]);
  });

  it('una version invalida no se prepara ni se activa', async () => {
    const files = gtfs('malo');
    files['trips.txt'] = files['trips.txt'].replace('R1,L,T2', 'R9,L,T2');
    await cli(`registrar --feed metro --zip ${save('malo.zip', files)}`);
    expect(await cli('validar --feed metro --version malo')).toMatchObject({ exitCode: 3, ok: false, status: 'FAILED' });
    expect(await cli('preparar --feed metro --version malo')).toMatchObject({ exitCode: 3 });
    expect(await publish('metro', 'malo')).toMatchObject({ exitCode: 3 });
  });

  it('no activa ids que ya usa otro feed y conserva la red anterior', async () => {
    await prepare('metro', 'v1', gtfs('v1'));
    await publish('metro', 'v1');
    await prepare('buses', 'b1', gtfs('b1'));
    expect(await cli('comparar --feed buses --version b1')).toMatchObject({ exitCode: 3 });
    const result = await publish('buses', 'b1');
    expect(result).toMatchObject({ exitCode: 3 });
    expect(result.repeatedIds).toContain('route:R1');
    expect(await ds.query('SELECT DISTINCT feed_id FROM network.trip')).toEqual([{ feed_id: 'metro' }]);
  });

  it('si la activacion falla a la mitad, sigue la version anterior', async () => {
    await prepare('metro', 'v1', gtfs('v1'));
    await publish('metro', 'v1');
    await prepare('metro', 'v2', gtfs('v2'));
    await ds.query("UPDATE network_staging.trip SET pattern_id = gen_random_uuid() WHERE trip_id = 'T2'");
    expect(await publish('metro', 'v2')).toMatchObject({ exitCode: 1, ok: false });
    expect(await count('network.trip')).toBe(2);
    expect((await cli('estado')).versions.filter((v: any) => v.isActive)).toMatchObject([{ version: 'v1' }]);
  });

  it('rechaza un zip distinto con la misma version, otro nombre o un checksum inesperado', async () => {
    const path = save('v1.zip', gtfs('v1'));
    expect(await cli(`registrar --feed metro --zip ${path} --sha256 ${'0'.repeat(64)}`)).toMatchObject({ exitCode: 3 });
    await cli(`registrar --feed metro --zip ${path}`);
    expect(await cli(`registrar --feed buses --zip ${path}`)).toMatchObject({ exitCode: 3 });
    const other = save('otro.zip', gtfs('v1', 'X-'));
    expect(await cli(`registrar --feed metro --zip ${other}`)).toMatchObject({ exitCode: 3 });
    save('v1.zip', gtfs('v1', 'X-'));
    expect(await cli('validar --feed metro --version v1')).toMatchObject({ exitCode: 3 });
  });

  it('una sola carga a la vez: la segunda avisa que se puede reintentar', async () => {
    await prepare('metro', 'v1', gtfs('v1'));
    const other = ds.createQueryRunner();
    await other.query("SELECT pg_advisory_lock(hashtext('network-gtfs'))");
    try {
      expect(await publish('metro', 'v1')).toMatchObject({ exitCode: 1, error: 'Hay otra carga de GTFS en curso' });
    } finally {
      await other.query("SELECT pg_advisory_unlock(hashtext('network-gtfs'))");
      await other.release();
    }
    expect(await publish('metro', 'v1')).toMatchObject({ exitCode: 0 });
  });

  it('un uso incorrecto o un archivo que no es zip responden con error claro', async () => {
    expect(await cli('volar')).toMatchObject({ exitCode: 2, ok: false });
    expect(await cli('validar --feed metro')).toMatchObject({ exitCode: 2, error: 'Falta --version' });
    expect(await cli('registrar --feed metro --zip no-existe.zip')).toMatchObject({ exitCode: 3 });
    const path = join(dir, 'texto.zip').replace(/\\/g, '/');
    writeFileSync(path, 'no soy un zip');
    expect(await cli(`registrar --feed metro --zip ${path}`)).toMatchObject({ exitCode: 3, error: 'El archivo no es un zip valido' });
  });
});
