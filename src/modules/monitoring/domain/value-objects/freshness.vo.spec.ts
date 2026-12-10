import { freshnessOf } from './freshness.vo';

describe('freshnessOf', () => {
  const t = { freshS: 180, staleS: 900 };
  const now = new Date('2026-12-09T12:00:00Z');

  it('clasifica por segundos desde la ultima posicion', () => {
    expect(freshnessOf(new Date('2026-12-09T11:58:00Z'), now, t)).toBe('FRESH');
    expect(freshnessOf(new Date('2026-12-09T11:50:00Z'), now, t)).toBe('STALE');
    expect(freshnessOf(new Date('2026-12-09T11:40:00Z'), now, t)).toBe('OFFLINE');
  });

  it('los limites son inclusivos', () => {
    expect(freshnessOf(new Date(now.getTime() - 180_000), now, t)).toBe('FRESH');
    expect(freshnessOf(new Date(now.getTime() - 900_000), now, t)).toBe('STALE');
  });
});
