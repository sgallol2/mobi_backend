import { Inject, Injectable } from '@nestjs/common';
import { GEOCODER, Geocoder } from '../../../../shared/application/ports/geocoder.port';
import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { Place } from '../../../../shared/domain/value-objects/place.vo';

/** Nombre de un punto marcado en el mapa. */
@Injectable()
export class FindPlaceAtPointUseCase {
  constructor(@Inject(GEOCODER) private readonly geocoder: Geocoder) {}

  execute(point: LatLon): Promise<Place | null> {
    return this.geocoder.reverse(point);
  }
}
