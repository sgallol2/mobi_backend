import { Logger, Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { GTFS_FEED_SOURCE } from './application/ports/gtfs-feed-source.port';
import { GetActiveNetworkCatalogUseCase } from './application/use-cases/get-active-network-catalog.use-case';
import { GtfsDirectorySource } from './infrastructure/adapters/gtfs-directory/gtfs-directory.source';

/**
 * Gestion de la Red: catalogo GTFS estatico (rutas, viajes, trazados) y su version vigente.
 * Hacia otros modulos solo expone GetActiveNetworkCatalogUseCase. Ver README.md.
 */
@Module({
  providers: [
    {
      provide: GTFS_FEED_SOURCE,
      inject: [ConfigService],
      useFactory: (config: ConfigService) => {
        const log = new Logger('NetworkModule');
        // MONITORING_GTFS_DIR se acepta por compatibilidad con los .env anteriores.
        const dir = config.get<string>('NETWORK_GTFS_DIR') ?? config.get<string>('MONITORING_GTFS_DIR');
        const source = new GtfsDirectorySource(dir);
        const catalog = source.current();
        if (catalog) log.log(`GTFS cargado desde ${dir}: ${JSON.stringify(catalog.summary)}`);
        else log.warn('NETWORK_GTFS_DIR no definido: no hay catalogo de la red');
        return source;
      },
    },
    GetActiveNetworkCatalogUseCase,
  ],
  exports: [GetActiveNetworkCatalogUseCase],
})
export class NetworkModule {}
