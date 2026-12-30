import { Injectable, Logger } from '@nestjs/common';
import { GetRouteLinesUseCase } from '../../../../network/application/use-cases/get-route-lines.use-case';
import { ListActiveFeedsUseCase } from '../../../../network/application/use-cases/list-active-feeds.use-case';
import { NetworkCatalogPort } from '../../../application/ports/network-catalog.port';
import { NetworkLine, NetworkSnapshot } from '../../../domain/value-objects/network-snapshot.vo';

/** Cada cuanto se revisa si se activo otra version del GTFS. */
export const VERSION_CHECK_MS = 60_000;

/**
 * Adaptador del puerto hacia Gestion de la Red dentro del monolito: llama a los casos de uso que
 * exporta NetworkModule. Si Red pasa a ser un servicio aparte, se reemplaza por un cliente remoto.
 *
 * Guarda en memoria solo las rutas con telemetria: cada una se pide la primera vez que llega un evento
 * suyo y se descarta cuando cambia la version de su feed.
 */
@Injectable()
export class NetworkModuleCatalogAdapter implements NetworkCatalogPort {
  private readonly log = new Logger(NetworkModuleCatalogAdapter.name);
  private readonly lines = new Map<string, NetworkLine & { feedId: string }>();
  /** Rutas que no existen, para no pedirlas con cada lote. Se olvidan en cada revision. */
  private readonly unknown = new Set<string>();
  private hasNetwork = false;
  private checkedAt = -Infinity;

  constructor(
    private readonly getRouteLines: GetRouteLinesUseCase,
    private readonly listActiveFeeds: ListActiveFeedsUseCase,
  ) {}

  async linesOf(routeIds: ReadonlySet<string>): Promise<NetworkSnapshot | null> {
    if (Date.now() - this.checkedAt >= VERSION_CHECK_MS) await this.checkVersions();
    if (!this.hasNetwork) return null;

    const missing = [...routeIds].filter((id) => !this.lines.has(id) && !this.unknown.has(id));
    if (missing.length) {
      for (const line of await this.getRouteLines.execute(missing)) {
        this.lines.set(line.routeId, line);
        this.log.log(`Ruta ${line.routeId} cargada (${line.version}): ${line.shapes.size} trazados, ${line.trips.size} viajes`);
      }
      for (const id of missing) if (!this.lines.has(id)) this.unknown.add(id);
    }
    return this.lines;
  }

  private async checkVersions(): Promise<void> {
    const feeds = await this.listActiveFeeds.execute();
    const versions = new Map(feeds.map((f) => [f.feedId, f.version]));
    for (const [routeId, line] of this.lines) {
      if (versions.get(line.feedId) !== line.version) this.lines.delete(routeId);
    }
    this.unknown.clear();
    this.hasNetwork = feeds.length > 0;
    if (!this.hasNetwork) this.log.warn('No hay ningun GTFS cargado en la base: las posiciones quedan UNMATCHED');
    this.checkedAt = Date.now();
  }
}
