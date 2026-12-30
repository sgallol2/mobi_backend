import { Module } from '@nestjs/common';
import { AccessibilityModule } from '../accessibility/accessibility.module';
import { NetworkModule } from '../network/network.module';
import { photonGeocoderProvider } from '../../shared/infrastructure/adapters/photon/photon-geocoder.provider';
import { JOURNEY_REPOSITORY } from './application/ports/journey.repository';
import { NETWORK_VERSIONS } from './application/ports/network-versions.port';
import { ExpireJourneysUseCase } from './application/use-cases/expire-journeys.use-case';
import { FindPlaceAtPointUseCase } from './application/use-cases/find-place-at-point.use-case';
import { PlanJourneyUseCase } from './application/use-cases/plan-journey.use-case';
import { SearchPlacesUseCase } from './application/use-cases/search-places.use-case';
import { NetworkModuleVersionsAdapter } from './infrastructure/adapters/network/network-module-versions.adapter';
import { PostgresJourneyRepository } from './infrastructure/adapters/postgres/postgres-journey.repository';
import { JourneyExpiryScheduler } from './infrastructure/adapters/schedule/journey-expiry.scheduler';
import { otpRoutePlannerProvider } from './infrastructure/adapters/otp/otp-route-planner.provider';
import { JourneysController } from './presentation/journeys.controller';

/**
 * Viajes: busqueda de origen y destino y planificacion; las alternativas se guardan para poder iniciar el viaje.
 * El inicio, el viaje activo y los eventos estan por crear. Ver README.md.
 */
@Module({
  imports: [AccessibilityModule, NetworkModule],
  controllers: [JourneysController],
  providers: [
    photonGeocoderProvider,
    otpRoutePlannerProvider,
    { provide: JOURNEY_REPOSITORY, useClass: PostgresJourneyRepository },
    { provide: NETWORK_VERSIONS, useClass: NetworkModuleVersionsAdapter },
    SearchPlacesUseCase,
    FindPlaceAtPointUseCase,
    PlanJourneyUseCase,
    ExpireJourneysUseCase,
    JourneyExpiryScheduler,
  ],
})
export class JourneysModule {}
