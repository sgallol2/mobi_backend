import { Inject, Injectable } from '@nestjs/common';
import { GEOCODER, Geocoder } from '../../../../shared/application/ports/geocoder.port';
import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { Place } from '../../../../shared/domain/value-objects/place.vo';

const MAX_SUGGESTIONS = 5;

/** Sugerencias de origen y destino mientras la persona escribe. */
@Injectable()
export class SearchPlacesUseCase {
  constructor(@Inject(GEOCODER) private readonly geocoder: Geocoder) {}

  execute(text: string, near?: LatLon): Promise<Place[]> {
    return this.geocoder.search(text, { near, limit: MAX_SUGGESTIONS });
  }
}
