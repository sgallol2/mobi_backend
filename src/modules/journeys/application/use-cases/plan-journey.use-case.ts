import { Inject, Injectable } from '@nestjs/common';
import { NotFoundError } from '../../../../shared/domain/domain-error';
import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import { GetAccessibilityProfileUseCase } from '../../../accessibility/application/use-cases/get-accessibility-profile.use-case';
import type { ReviewedItinerary } from '../../domain/entities/itinerary.entity';
import type { ConstraintSnapshot } from '../../domain/entities/journey.entity';
import { reviewItineraries } from '../../domain/services/itinerary-review';
import { JOURNEY_REPOSITORY, JourneyRepository } from '../ports/journey.repository';
import { NETWORK_VERSIONS, NetworkVersionsPort } from '../ports/network-versions.port';
import { ROUTE_PLANNER, RoutePlanner } from '../ports/route-planner.port';

export interface PlanJourneyInput {
  userId: string;
  origin: LatLon;
  destination: LatLon;
  departure?: Date;
}

export interface JourneyPlan {
  /** true si se planifico sin escalones segun el perfil. */
  stepFree: boolean;
  /** null si no hubo alternativas: no se guarda nada. */
  journeyId: string | null;
  itineraries: (ReviewedItinerary & { itineraryId: string })[];
}

@Injectable()
export class PlanJourneyUseCase {
  constructor(
    @Inject(ROUTE_PLANNER) private readonly planner: RoutePlanner,
    private readonly getProfile: GetAccessibilityProfileUseCase,
    @Inject(JOURNEY_REPOSITORY) private readonly journeys: JourneyRepository,
    @Inject(NETWORK_VERSIONS) private readonly network: NetworkVersionsPort,
  ) {}

  async execute({ userId, origin, destination, departure = new Date() }: PlanJourneyInput): Promise<JourneyPlan> {
    const constraints = await this.constraintsOf(userId);
    const stepFree = constraints.stepFreeRequired;
    const candidates = await this.planner.plan({ origin, destination, departure, wheelchair: stepFree });
    const itineraries = reviewItineraries(candidates, stepFree);
    if (!itineraries.length) return { stepFree, journeyId: null, itineraries: [] };

    const saved = await this.journeys.savePlanned({
      userId,
      origin,
      destination,
      requestedTime: departure,
      gtfsVersions: await this.network.activeVersions(),
      constraints,
      itineraries,
    });
    return {
      stepFree,
      journeyId: saved.journeyId,
      itineraries: itineraries.map((it, i) => ({ ...it, itineraryId: saved.itineraryIds[i] })),
    };
  }

  /** Sin perfil la persona no declaro necesidades: se planifica sin restricciones. */
  private async constraintsOf(userId: string): Promise<ConstraintSnapshot> {
    try {
      const { stepFreeRequired, maxSlopePct, maxWalkM, transferTimeFactor } = await this.getProfile.execute(userId);
      return { profileApplied: true, stepFreeRequired, maxSlopePct, maxWalkM, transferTimeFactor };
    } catch (error) {
      if (!(error instanceof NotFoundError)) throw error;
      return {
        profileApplied: false,
        stepFreeRequired: false,
        maxSlopePct: null,
        maxWalkM: null,
        transferTimeFactor: null,
      };
    }
  }
}
