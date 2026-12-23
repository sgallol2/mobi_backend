import { Controller, Get, Query } from '@nestjs/common';
import type { Place } from '../../../shared/domain/value-objects/place.vo';
import { FindPlaceAtPointUseCase } from '../application/use-cases/find-place-at-point.use-case';
import { SearchPlacesUseCase } from '../application/use-cases/search-places.use-case';
import { ReversePlaceDto } from './dto/reverse-place.dto';
import { SearchPlacesDto } from './dto/search-places.dto';

@Controller('journeys')
export class JourneysController {
  constructor(
    private readonly searchPlaces: SearchPlacesUseCase,
    private readonly findPlaceAtPoint: FindPlaceAtPointUseCase,
  ) {}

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
