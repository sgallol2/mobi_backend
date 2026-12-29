import { Module } from '@nestjs/common';
import { AccessibilityModule } from '../accessibility/accessibility.module';
import { photonGeocoderProvider } from '../../shared/infrastructure/adapters/photon/photon-geocoder.provider';
import { FindPlaceAtPointUseCase } from './application/use-cases/find-place-at-point.use-case';
import { PlanJourneyUseCase } from './application/use-cases/plan-journey.use-case';
import { SearchPlacesUseCase } from './application/use-cases/search-places.use-case';
import { otpRoutePlannerProvider } from './infrastructure/adapters/otp/otp-route-planner.provider';
import { JourneysController } from './presentation/journeys.controller';

/**
 * Viajes: busqueda de origen y destino y planificacion (sin guardar nada). Las tablas, el viaje
 * activo y los eventos estan por crear. Ver README.md.
 */
@Module({
  imports: [AccessibilityModule],
  controllers: [JourneysController],
  providers: [
    photonGeocoderProvider,
    otpRoutePlannerProvider,
    SearchPlacesUseCase,
    FindPlaceAtPointUseCase,
    PlanJourneyUseCase,
  ],
})
export class JourneysModule {}
