import { Logger } from '@nestjs/common';
import { UnavailableError, UnprocessableError } from '../../../../../shared/domain/domain-error';
import type { PlanRequest, RoutePlanner } from '../../../application/ports/route-planner.port';
import type {
  Accessibility,
  CandidateItinerary,
  CandidateLeg,
  LegPlace,
} from '../../../domain/entities/itinerary.entity';

/** OTP corta a los 10 s (router-config); un poco mas para recibir su respuesta. */
const TIMEOUT_MS = 12_000;

const QUERY = `
query Plan($origin: PlanLocationInput!, $destination: PlanLocationInput!, $departure: OffsetDateTime!,
           $window: Duration, $preferences: PlanPreferencesInput) {
  planConnection(
    origin: { location: $origin }
    destination: { location: $destination }
    dateTime: { earliestDeparture: $departure }
    searchWindow: $window
    preferences: $preferences
    first: 5
  ) {
    routingErrors { code }
    edges { node {
      start end duration walkDistance numberOfTransfers
      legs {
        mode transitLeg distance geometry: legGeometry { points }
        start { scheduledTime } end { scheduledTime }
        from { name lat lon stop { wheelchairBoarding } }
        to { name lat lon stop { wheelchairBoarding } }
        route { gtfsId shortName longName color }
        trip { wheelchairAccessible }
        steps { distance elevationProfile { distance elevation } }
      }
    } }
  }
}`;

type OtpAccessibility = 'NO_INFORMATION' | 'POSSIBLE' | 'NOT_POSSIBLE' | null;

interface OtpPlace {
  name: string | null;
  lat: number;
  lon: number;
  stop: { wheelchairBoarding: OtpAccessibility } | null;
}

export interface OtpLeg {
  mode: string;
  transitLeg: boolean;
  distance: number;
  geometry: { points: string };
  start: { scheduledTime: string };
  end: { scheduledTime: string };
  from: OtpPlace;
  to: OtpPlace;
  route: { gtfsId: string; shortName: string | null; longName: string | null; color: string | null } | null;
  trip: { wheelchairAccessible: OtpAccessibility } | null;
  steps: { distance: number; elevationProfile: { distance: number; elevation: number }[] | null }[] | null;
}

interface OtpResponse {
  errors?: { message: string }[];
  data?: {
    planConnection: {
      routingErrors: { code: string }[];
      edges: {
        node: {
          start: string;
          end: string;
          duration: number;
          walkDistance: number;
          numberOfTransfers: number;
          legs: OtpLeg[];
        };
      }[];
    } | null;
  };
}

const toAccessibility = (value: OtpAccessibility | undefined): Accessibility =>
  value === 'POSSIBLE' ? 'ACCESSIBLE' : value === 'NOT_POSSIBLE' ? 'NOT_ACCESSIBLE' : 'UNKNOWN';

const toPlace = ({ name, lat, lon }: OtpPlace): LegPlace => ({ name: name ?? '', lat, lon });

/** La distancia del perfil de altura es relativa a cada paso: se acumula a lo largo del tramo. */
function toElevation(steps: OtpLeg['steps']): [number, number][] {
  let offset = 0;
  return (steps ?? []).flatMap((step) => {
    const points = (step.elevationProfile ?? []).map(
      (p): [number, number] => [offset + p.distance, p.elevation],
    );
    offset += step.distance;
    return points;
  });
}

function toLeg(leg: OtpLeg): CandidateLeg {
  return {
    mode: leg.mode,
    transit: leg.transitLeg,
    start: leg.start.scheduledTime,
    end: leg.end.scheduledTime,
    distanceM: Math.round(leg.distance),
    from: toPlace(leg.from),
    to: toPlace(leg.to),
    route: leg.route && {
      routeId: leg.route.gtfsId.slice(leg.route.gtfsId.indexOf(':') + 1),
      shortName: leg.route.shortName,
      longName: leg.route.longName,
      color: leg.route.color,
    },
    geometry: leg.geometry.points,
    accessibility: leg.transitLeg
      ? [leg.trip?.wheelchairAccessible, leg.from.stop?.wheelchairBoarding, leg.to.stop?.wheelchairBoarding].map(
          toAccessibility,
        )
      : [],
    elevation: leg.transitLeg ? [] : toElevation(leg.steps),
  };
}

export class OtpRoutePlanner implements RoutePlanner {
  private readonly log = new Logger(OtpRoutePlanner.name);
  private inFlight = 0;

  constructor(
    private readonly baseUrl: string | undefined,
    private readonly maxConcurrent: number,
  ) {}

  async plan({ origin, destination, departure, wheelchair }: PlanRequest): Promise<CandidateItinerary[]> {
    if (!this.baseUrl) throw new UnavailableError('La planificacion de rutas no esta configurada');
    // Rechazar es mejor que encolar: cada consulta ocupa un nucleo del motor durante segundos.
    if (this.inFlight >= this.maxConcurrent) {
      throw new UnavailableError('El motor de rutas esta ocupado, intenta de nuevo');
    }
    this.inFlight++;
    try {
      const location = ([latitude, longitude]: readonly [number, number]) => ({
        coordinate: { latitude, longitude },
      });
      return await this.query({
        origin: location(origin),
        destination: location(destination),
        departure: departure.toISOString(),
        // En silla, sin ventana muchas consultas pasan de 10 s (infra/otp/README.md).
        window: wheelchair ? 'PT10M' : null,
        preferences: wheelchair ? { accessibility: { wheelchair: { enabled: true } } } : null,
      });
    } finally {
      this.inFlight--;
    }
  }

  private async query(variables: Record<string, unknown>): Promise<CandidateItinerary[]> {
    let body: OtpResponse;
    try {
      const response = await fetch(`${this.baseUrl}/otp/gtfs/v1`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ query: QUERY, variables }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      body = (await response.json()) as OtpResponse;
    } catch (error) {
      return this.unavailable((error as Error).message);
    }
    // OTP responde 200 tambien cuando falla o corta por tiempo.
    const plan = body.data?.planConnection;
    if (body.errors?.length || !plan) return this.unavailable(body.errors?.[0]?.message ?? 'sin planConnection');

    const codes = plan.routingErrors.map((e) => e.code);
    if (!plan.edges.length && codes.some((c) => c === 'OUTSIDE_BOUNDS' || c === 'LOCATION_NOT_FOUND')) {
      throw new UnprocessableError('El origen o el destino estan fuera del area de servicio', {
        code: 'OUT_OF_SERVICE_AREA',
      });
    }
    return plan.edges.map(({ node }) => ({
      start: node.start,
      end: node.end,
      durationS: node.duration,
      walkDistanceM: Math.round(node.walkDistance),
      transfers: node.numberOfTransfers,
      legs: node.legs.map(toLeg),
    }));
  }

  /** El detalle va al log, sin coordenadas; la app solo recibe el 503. */
  private unavailable(reason: string): never {
    this.log.warn(`OTP no respondio: ${reason.slice(0, 200)}`);
    throw new UnavailableError('La planificacion de rutas no esta disponible');
  }
}
