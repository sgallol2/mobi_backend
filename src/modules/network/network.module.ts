import { Module } from '@nestjs/common';
import { NETWORK_REPOSITORY } from './application/ports/network.repository';
import { GetRouteLinesUseCase } from './application/use-cases/get-route-lines.use-case';
import { GetRouteMapUseCase } from './application/use-cases/get-route-map.use-case';
import { ListActiveFeedsUseCase } from './application/use-cases/list-active-feeds.use-case';
import { ListRouteMapsUseCase } from './application/use-cases/list-route-maps.use-case';
import { ListRoutesUseCase } from './application/use-cases/list-routes.use-case';
import { PostgresNetworkRepository } from './infrastructure/adapters/postgres/postgres-network.repository';
import { NetworkController } from './presentation/network.controller';

/**
 * Gestion de la Red: consulta de la red vigente (rutas, trazados, paraderos y viajes) guardada en la base.
 * Por HTTP da las rutas y su GeoJSON para mapas (GET /network/...); a otros modulos, las lineas que pidan y
 * las versiones vigentes. La carga del GTFS es un comando aparte (src/cli). Ver README.md.
 */
@Module({
  controllers: [NetworkController],
  providers: [
    { provide: NETWORK_REPOSITORY, useClass: PostgresNetworkRepository },
    ListRoutesUseCase,
    GetRouteMapUseCase,
    ListRouteMapsUseCase,
    GetRouteLinesUseCase,
    ListActiveFeedsUseCase,
  ],
  exports: [GetRouteLinesUseCase, ListActiveFeedsUseCase],
})
export class NetworkModule {}
