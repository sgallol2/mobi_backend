/** Resumen de una version guardada, con lo necesario para compararla con otra. */
export interface FeedSnapshot {
  routes: SnapshotItem[];
  stops: SnapshotItem[];
  /** Identificadores de los trazados y viajes. */
  shapeIds: string[];
  tripIds: string[];
}

export interface SnapshotItem {
  id: string;
  label: string;
  /** Aspecto -> huella; si cambia la huella, cambio ese aspecto (p. ej. datos, recorrido). */
  aspects: Record<string, string>;
}

export interface ItemRef {
  id: string;
  label: string;
}

export interface ItemsDiff {
  added: { total: number; items: ItemRef[] };
  removed: { total: number; items: ItemRef[] };
  changed: { total: number; items: (ItemRef & { aspects: string[] })[] };
}

export interface FeedDiff {
  routes: ItemsDiff;
  stops: ItemsDiff;
  shapes: { added: number; removed: number };
  trips: { added: number; removed: number };
}

function diffItems(before: SnapshotItem[], after: SnapshotItem[], limit: number): ItemsDiff {
  const old = new Map(before.map((x) => [x.id, x]));
  const current = new Set(after.map((x) => x.id));
  const page = <T>(items: T[]) => ({ total: items.length, items: items.slice(0, limit) });
  const ref = ({ id, label }: SnapshotItem): ItemRef => ({ id, label });
  return {
    added: page(after.filter((x) => !old.has(x.id)).map(ref)),
    removed: page(before.filter((x) => !current.has(x.id)).map(ref)),
    changed: page(
      after.flatMap((x) => {
        const previous = old.get(x.id);
        const aspects = previous ? Object.keys(x.aspects).filter((a) => x.aspects[a] !== previous.aspects[a]) : [];
        return aspects.length ? [{ ...ref(x), aspects }] : [];
      }),
    ),
  };
}

function diffIds(before: string[], after: string[]): { added: number; removed: number } {
  const old = new Set(before);
  const current = new Set(after);
  return {
    added: after.filter((id) => !old.has(id)).length,
    removed: before.filter((id) => !current.has(id)).length,
  };
}

/** Diferencias entre la version activa y la preparada, para que una persona decida si se publica. */
export function diffFeeds(active: FeedSnapshot, staged: FeedSnapshot, limit = 50): FeedDiff {
  return {
    routes: diffItems(active.routes, staged.routes, limit),
    stops: diffItems(active.stops, staged.stops, limit),
    shapes: diffIds(active.shapeIds, staged.shapeIds),
    trips: diffIds(active.tripIds, staged.tripIds),
  };
}
