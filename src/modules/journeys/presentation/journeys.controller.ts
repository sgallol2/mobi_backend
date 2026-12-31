import { Body, Controller, Get, HttpCode, Post, Query } from '@nestjs/common';
import { CurrentUser } from '../../auth/presentation/decorators/current-user.decorator';
import { User } from '../../users/domain/entities/user.entity';
import type { Place } from '../../../shared/domain/value-objects/place.vo';
import { FindPlaceAtPointUseCase } from '../application/use-cases/find-place-at-point.use-case';
import { JourneyPlan, PlanJourneyUseCase } from '../application/use-cases/plan-journey.use-case';
import { SearchPlacesUseCase } from '../application/use-cases/search-places.use-case';
import { PlanJourneyDto } from './dto/plan-journey.dto';
import { ReversePlaceDto } from './dto/reverse-place.dto';
import { SearchPlacesDto } from './dto/search-places.dto';

@Controller('journeys')
export class JourneysController {
  constructor(
    private readonly searchPlaces: SearchPlacesUseCase,
    private readonly findPlaceAtPoint: FindPlaceAtPointUseCase,
    private readonly planJourney: PlanJourneyUseCase,
  ) {}

  /** POST para que las ubicaciones no queden en la URL (ni en los logs de acceso). Guarda el viaje como PLANNED. */
  @Post('plan')
  @HttpCode(200)
  plan(@CurrentUser() user: User, @Body() dto: PlanJourneyDto): Promise<JourneyPlan> {
    return this.planJourney.execute({
      userId: user.userId,
      origin: [dto.origin.lat, dto.origin.lon],
      destination: [dto.destination.lat, dto.destination.lon],
      departure: dto.departureTime ? new Date(dto.departureTime) : undefined,
    });
  }

  @Get('places/search')
  async search(@Query() { q, lat, lon }: SearchPlacesDto): Promise<{ places: Place[] }> {
    const near = lat !== undefined && lon !== undefined ? ([lat, lon] as const) : undefined;
    return { places: await this.searchPlaces.execute(q, near) };
  }

  @Get('places/reverse')
  async reverse(@Query() { lat, lon }: ReversePlaceDto): Promise<{ place: Place | null }> {
    return { place: await this.findPlaceAtPoint.execute([lat, lon]) };
  }
}
