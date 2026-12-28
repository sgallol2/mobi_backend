import { Module } from '@nestjs/common';
import { photonGeocoderProvider } from '../../shared/infrastructure/adapters/photon/photon-geocoder.provider';
import { FindPlaceAtPointUseCase } from './application/use-cases/find-place-at-point.use-case';
import { SearchPlacesUseCase } from './application/use-cases/search-places.use-case';
import { JourneysController } from './presentation/journeys.controller';

/**
 * Viajes. Por ahora solo la busqueda de origen y destino (GET /journeys/places/...); la
 * planificacion, las tablas y los eventos estan por crear. Ver README.md.
 */
@Module({
  controllers: [JourneysController],
  providers: [photonGeocoderProvider, SearchPlacesUseCase, FindPlaceAtPointUseCase],
})
export class JourneysModule {}
