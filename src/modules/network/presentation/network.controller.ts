import { Controller, Get, Header, Param, Res } from '@nestjs/common';
import type { Response } from 'express';
import { Public } from '../../auth/presentation/decorators/public.decorator';
import { GetRouteMapUseCase } from '../application/use-cases/get-route-map.use-case';
import { ListRoutesUseCase, RouteList } from '../application/use-cases/list-routes.use-case';
import { RouteFeatureCollection, toRouteGeoJson } from './route-geojson';

/**
 * Red de transporte para mapas. Publico, como el GTFS estatico de cualquier agencia: no expone
 * nada de las personas usuarias.
 */
@Controller('network')
export class NetworkController {
  constructor(
    private readonly listRoutes: ListRoutesUseCase,
    private readonly getRouteMap: GetRouteMapUseCase,
  ) {}

  @Public()
  @Get('routes')
  @Header('Cache-Control', 'public, max-age=300')
  routes(): RouteList {
    return this.listRoutes.execute();
  }

  /** Trazados (LineString) y paraderos (Point) de la ruta, en GeoJSON (RFC 7946). */
  @Public()
  @Get('routes/:routeId/geojson')
  routeGeoJson(
    @Param('routeId') routeId: string,
    @Res({ passthrough: true }) res?: Response,
  ): RouteFeatureCollection {
    const geo = toRouteGeoJson(this.getRouteMap.execute(routeId));
    // Solo en la respuesta buena: con @Header un 404 tambien saldria como application/geo+json.
    res?.type('application/geo+json').set('Cache-Control', 'public, max-age=300');
    return geo;
  }
}
