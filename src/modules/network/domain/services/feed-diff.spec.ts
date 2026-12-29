import { diffFeeds, FeedSnapshot } from './feed-diff';

const item = (id: string, recorrido = 'x') => ({ id, label: `Ruta ${id}`, aspects: { datos: 'd', recorrido } });
const snapshot = (routes: FeedSnapshot['routes'], tripIds: string[] = []): FeedSnapshot =>
  ({ routes, stops: [], shapeIds: [], tripIds });

describe('diffFeeds', () => {
  it('separa lo nuevo, lo eliminado y lo que cambio, con el aspecto que cambio', () => {
    const { routes } = diffFeeds(snapshot([item('1'), item('2'), item('3')]), snapshot([item('1'), item('2', 'y'), item('4')]));
    expect(routes.added).toEqual({ total: 1, items: [{ id: '4', label: 'Ruta 4' }] });
    expect(routes.removed).toEqual({ total: 1, items: [{ id: '3', label: 'Ruta 3' }] });
    expect(routes.changed).toEqual({ total: 1, items: [{ id: '2', label: 'Ruta 2', aspects: ['recorrido'] }] });
  });

  it('el limite recorta la lista, no el total', () => {
    const { routes } = diffFeeds(snapshot([]), snapshot([item('1'), item('2'), item('3')]), 2);
    expect(routes.added.total).toBe(3);
    expect(routes.added.items).toHaveLength(2);
  });

  it('de los viajes solo cuenta', () => {
    expect(diffFeeds(snapshot([], ['a', 'b']), snapshot([], ['b', 'c', 'd'])).trips).toEqual({ added: 2, removed: 1 });
  });
});
