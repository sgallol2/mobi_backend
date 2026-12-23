import { Logger } from '@nestjs/common';
import type { Geocoder, SearchOptions } from '../../../application/ports/geocoder.port';
import { UnavailableError } from '../../../domain/domain-error';
import type { LatLon } from '../../../domain/value-objects/geo-point.vo';
import type { Place } from '../../../domain/value-objects/place.vo';

/** Valle de Aburra (minLon,minLat,maxLon,maxLat): el mismo bbox de infra/otp/versions.json. */
export const VALLE_DE_ABURRA_BBOX = '-75.80,5.98,-75.25,6.50';
const REVERSE_RADIUS_KM = 0.2;
const TIMEOUT_MS = 3000;

interface PhotonFeature {
  geometry: { coordinates: [lon: number, lat: number] };
  properties: Partial<Record<'name' | 'street' | 'housenumber' | 'locality' | 'district' | 'city', string>>;
}

export class PhotonGeocoder implements Geocoder {
  private readonly log = new Logger(PhotonGeocoder.name);

  /** Sin `baseUrl` (PHOTON_URL vacio) toda consulta responde "no disponible". */
  constructor(private readonly baseUrl: string | undefined) {}

  async search(text: string, { near, limit }: SearchOptions): Promise<Place[]> {
    const params = new URLSearchParams({ q: text, limit: String(limit), bbox: VALLE_DE_ABURRA_BBOX });
    if (near) {
      params.set('lat', String(near[0]));
      params.set('lon', String(near[1]));
    }
    return this.request('api', params);
  }

  async reverse([lat, lon]: LatLon): Promise<Place | null> {
    const params = new URLSearchParams({
      lat: String(lat),
      lon: String(lon),
      radius: String(REVERSE_RADIUS_KM),
      limit: '1',
    });
    return (await this.request('reverse', params))[0] ?? null;
  }

  private async request(path: 'api' | 'reverse', params: URLSearchParams): Promise<Place[]> {
    if (!this.baseUrl) throw new UnavailableError('La geocodificacion no esta configurada');
    try {
      const response = await fetch(`${this.baseUrl.replace(/\/+$/, '')}/${path}?${params}`, {
        headers: { 'accept-language': 'es' },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = (await response.json()) as { features: PhotonFeature[] };
      // OSM suele tener el mismo sitio como varios elementos: se deja el primero de cada texto.
      const unique = new Map<string, Place>();
      for (const place of body.features.flatMap(toPlace)) {
        const key = `${place.label}|${place.context}`;
        if (!unique.has(key)) unique.set(key, place);
      }
      return [...unique.values()];
    } catch (error) {
      // Nunca se registra la URL: el texto y las coordenadas revelan donde esta o va la persona.
      this.log.warn(`Photon /${path} fallo: ${(error as Error).message}`);
      throw new UnavailableError('La geocodificacion no esta disponible');
    }
  }
}

/** Devuelve [] si el elemento no tiene nada que mostrar. */
function toPlace({ geometry, properties: p }: PhotonFeature): Place[] {
  const street = [p.street, p.housenumber].filter(Boolean).join(' ');
  const label = p.name || street || p.locality || p.district || p.city;
  if (!label) return [];
  const context = [...new Set([street, p.district ?? p.locality, p.city])].filter((v) => v && v !== label);
  const [lon, lat] = geometry.coordinates;
  return [{ label, context: context.join(', '), lat, lon }];
}
