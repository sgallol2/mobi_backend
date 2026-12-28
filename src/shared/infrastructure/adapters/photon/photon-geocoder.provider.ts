import type { Provider } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { GEOCODER } from '../../../application/ports/geocoder.port';
import { PhotonGeocoder } from './photon-geocoder';

/** Puerto GEOCODER -> Photon. Se agrega a los providers del modulo que geocodifica. */
export const photonGeocoderProvider: Provider = {
  provide: GEOCODER,
  inject: [ConfigService],
  useFactory: (config: ConfigService) => new PhotonGeocoder(config.get<string>('PHOTON_URL')),
};
