import { Inject, Injectable } from '@nestjs/common';
import { NotFoundError } from '../../../../shared/domain/domain-error';
import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import { GetAccessibilityProfileUseCase } from '../../../accessibility/application/use-cases/get-accessibility-profile.use-case';
import type { ReviewedItinerary } from '../../domain/entities/itinerary.entity';
import { reviewItineraries } from '../../domain/services/itinerary-review';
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
  itineraries: ReviewedItinerary[];
}

@Injectable()
export class PlanJourneyUseCase {
  constructor(
    @Inject(ROUTE_PLANNER) private readonly planner: RoutePlanner,
    private readonly getProfile: GetAccessibilityProfileUseCase,
  ) {}

  async execute({ userId, origin, destination, departure = new Date() }: PlanJourneyInput): Promise<JourneyPlan> {
    const stepFree = await this.stepFreeRequired(userId);
    const candidates = await this.planner.plan({ origin, destination, departure, wheelchair: stepFree });
    return { stepFree, itineraries: reviewItineraries(candidates, stepFree) };
  }

  /** Sin perfil la persona no declaro necesidades: se planifica sin restricciones. */
  private async stepFreeRequired(userId: string): Promise<boolean> {
    try {
      return (await this.getProfile.execute(userId)).stepFreeRequired;
    } catch (error) {
      if (error instanceof NotFoundError) return false;
      throw error;
    }
  }
}
