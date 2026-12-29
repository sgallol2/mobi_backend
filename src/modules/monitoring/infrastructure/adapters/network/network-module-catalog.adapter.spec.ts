import { GetRouteLinesUseCase } from '../../../../network/application/use-cases/get-route-lines.use-case';
import { ListActiveFeedsUseCase } from '../../../../network/application/use-cases/list-active-feeds.use-case';
import { NetworkModuleCatalogAdapter, VERSION_CHECK_MS } from './network-module-catalog.adapter';

describe('NetworkModuleCatalogAdapter', () => {
  let now: number;
  let feeds: Record<string, string>;
  const lines = jest.fn(async (ids: string[]) =>
    ids.filter((id) => id !== 'X').map((routeId) => {
      const feedId = routeId.startsWith('B') ? 'buses' : 'metro';
      return { routeId, feedId, version: feeds[feedId], shapes: new Map(), trips: new Map() };
    }));
  const active = jest.fn(async () => Object.entries(feeds).map(([feedId, version]) => ({ feedId, version })));
  let adapter: NetworkModuleCatalogAdapter;

  beforeEach(() => {
    now = 1_000_000;
    jest.spyOn(Date, 'now').mockImplementation(() => now);
    feeds = { metro: 'm1', buses: 'b1' };
    lines.mockClear();
    active.mockClear();
    adapter = new NetworkModuleCatalogAdapter(
      { execute: lines } as unknown as GetRouteLinesUseCase,
      { execute: active } as unknown as ListActiveFeedsUseCase,
    );
  });
  afterEach(() => jest.restoreAllMocks());

  it('pide cada ruta una sola vez, tambien las que no existen', async () => {
    await adapter.linesOf(new Set(['M1', 'X']));
    const net = await adapter.linesOf(new Set(['M1', 'X', 'B1']));
    expect(lines.mock.calls).toEqual([[['M1', 'X']], [['B1']]]);
    expect(net!.get('M1')!.version).toBe('m1');
    expect(net!.has('X')).toBe(false);
    expect(active).toHaveBeenCalledTimes(1);
  });

  it('al activarse otra version recarga solo las rutas de ese feed', async () => {
    await adapter.linesOf(new Set(['M1', 'B1']));
    feeds = { metro: 'm2', buses: 'b1' };
    now += VERSION_CHECK_MS - 1;
    expect((await adapter.linesOf(new Set(['M1', 'B1'])))!.get('M1')!.version).toBe('m1');
    now += 1;
    expect((await adapter.linesOf(new Set(['M1', 'B1'])))!.get('M1')!.version).toBe('m2');
    expect(lines.mock.calls).toEqual([[['M1', 'B1']], [['M1']]]);
  });

  it('sin GTFS en la base devuelve null y lo detecta cuando se carga', async () => {
    feeds = {};
    expect(await adapter.linesOf(new Set(['M1']))).toBeNull();
    feeds = { metro: 'm1' };
    now += VERSION_CHECK_MS;
    expect((await adapter.linesOf(new Set(['M1'])))!.has('M1')).toBe(true);
  });

  it('si la base falla, el error sube y el siguiente lote lo reintenta', async () => {
    active.mockRejectedValueOnce(new Error('base no disponible'));
    await expect(adapter.linesOf(new Set(['M1']))).rejects.toThrow('base no disponible');
    expect((await adapter.linesOf(new Set(['M1'])))!.has('M1')).toBe(true);
  });
});
