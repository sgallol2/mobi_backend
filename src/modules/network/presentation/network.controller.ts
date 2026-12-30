import { Controller, Get, Header, Param, Res } from '@nestjs/common';
import type { Response } from 'express';
import { Public } from '../../auth/presentation/decorators/public.decorator';
import { GetRouteMapUseCase } from '../application/use-cases/get-route-map.use-case';
import { ListRouteMapsUseCase } from '../application/use-cases/list-route-maps.use-case';
import { ListRoutesUseCase, RouteList } from '../application/use-cases/list-routes.use-case';
import { NetworkFeatureCollection, RouteFeatureCollection, toNetworkGeoJson, toRouteGeoJson } from './route-geojson';

/**
 * Red de transporte para mapas. Publico, como el GTFS estatico de cualquier agencia: no expone
 * nada de las personas usuarias.
 */
@Controller('network')
export class NetworkController {
  constructor(
    private readonly listRoutes: ListRoutesUseCase,
    private readonly getRouteMap: GetRouteMapUseCase,
    private readonly listRouteMaps: ListRouteMapsUseCase,
  ) {}

  @Public()
  @Get('routes')
  @Header('Cache-Control', 'public, max-age=300')
  routes(): Promise<RouteList> {
    return this.listRoutes.execute();
  }

  /** Todas las rutas en una sola respuesta, para dibujar la red completa. */
  @Public()
  @Get('routes/geojson')
  async networkGeoJson(@Res({ passthrough: true }) res?: Response): Promise<NetworkFeatureCollection> {
    return asGeoJson(toNetworkGeoJson(await this.listRouteMaps.execute()), res);
  }

  /** Trazados (LineString) y paraderos (Point) de la ruta, en GeoJSON (RFC 7946). */
  @Public()
  @Get('routes/:routeId/geojson')
  async routeGeoJson(
    @Param('routeId') routeId: string,
    @Res({ passthrough: true }) res?: Response,
  ): Promise<RouteFeatureCollection> {
    return asGeoJson(toRouteGeoJson(await this.getRouteMap.execute(routeId)), res);
  }
}

/** Solo en la respuesta buena: con @Header un 404 tambien saldria como application/geo+json. */
function asGeoJson<T>(geo: T, res?: Response): T {
  res?.type('application/geo+json').set('Cache-Control', 'public, max-age=300');
  return geo;
}
