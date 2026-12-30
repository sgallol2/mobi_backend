import { NotFoundError } from '../../../../shared/domain/domain-error';
import type { GetAccessibilityProfileUseCase } from '../../../accessibility/application/use-cases/get-accessibility-profile.use-case';
import type { Accessibility, CandidateItinerary, CandidateLeg } from '../../domain/entities/itinerary.entity';
import type { JourneyRepository } from '../ports/journey.repository';
import type { NetworkVersionsPort } from '../ports/network-versions.port';
import type { RoutePlanner } from '../ports/route-planner.port';
import { PlanJourneyUseCase } from './plan-journey.use-case';

const leg = (over: Partial<CandidateLeg>): CandidateLeg => ({
  mode: 'WALK',
  transit: false,
  start: '',
  end: '',
  distanceM: 100,
  from: { name: 'a', lat: 6.28, lon: -75.55 },
  to: { name: 'b', lat: 6.29, lon: -75.55 },
  route: null,
  geometry: '',
  accessibility: [],
  elevation: [],
  ...over,
});
const bus = (...accessibility: Accessibility[]) => leg({ mode: 'BUS', transit: true, accessibility });
const itinerary = (...legs: CandidateLeg[]): CandidateItinerary => ({
  start: '',
  end: '',
  durationS: 600,
  walkDistanceM: 100,
  transfers: 0,
  legs,
});

describe('PlanJourneyUseCase', () => {
  const planner: jest.Mocked<RoutePlanner> = { plan: jest.fn() };
  const profile = { execute: jest.fn() };
  const journeys: jest.Mocked<JourneyRepository> = { savePlanned: jest.fn(), expirePlanned: jest.fn() };
  const network: jest.Mocked<NetworkVersionsPort> = { activeVersions: jest.fn() };
  const useCase = new PlanJourneyUseCase(planner, profile as unknown as GetAccessibilityProfileUseCase, journeys, network);
  const run = () => useCase.execute({ userId: 'u', origin: [6.28, -75.55], destination: [6.25, -75.56] });
  // 3 m de subida en 30 m: 10 %
  const steep = leg({ elevation: [[0, 1500], [15, 1501.5], [30, 1503]] });
  const candidates = [
    itinerary(steep, bus('UNKNOWN', 'ACCESSIBLE', 'ACCESSIBLE')),
    itinerary(bus('ACCESSIBLE', 'NOT_ACCESSIBLE', 'ACCESSIBLE')),
  ];

  beforeEach(() => {
    jest.resetAllMocks();
    planner.plan.mockResolvedValue(candidates);
    journeys.savePlanned.mockResolvedValue({ journeyId: 'j1', itineraryIds: ['i1', 'i2'] });
    network.activeVersions.mockResolvedValue({ metro: 'v1' });
  });

  it('sin escalones: descarta lo no accesible y advierte lo desconocido y las cuestas', async () => {
    profile.execute.mockResolvedValue({ stepFreeRequired: true, maxSlopePct: 30 });

    const plan = await run();

    expect(planner.plan).toHaveBeenCalledWith(expect.objectContaining({ wheelchair: true }));
    expect(plan.itineraries).toHaveLength(1);
    expect(plan.itineraries[0].warnings).toEqual(['STEEP_SLOPE_ESTIMATED', 'ACCESSIBILITY_UNKNOWN']);
    expect(plan.itineraries[0].legs[0]).not.toHaveProperty('elevation');
  });

  it('sin perfil: no filtra ni advierte', async () => {
    profile.execute.mockRejectedValue(new NotFoundError('sin perfil'));

    const plan = await run();

    expect(plan.stepFree).toBe(false);
    expect(plan.itineraries).toHaveLength(2);
    expect(plan.itineraries.flatMap((i) => i.warnings)).toEqual([]);
  });

  it('guarda lo que muestra, con las restricciones y las versiones de la red', async () => {
    profile.execute.mockResolvedValue({ stepFreeRequired: true, maxSlopePct: 6, maxWalkM: 500, transferTimeFactor: 2 });

    const plan = await run();

    expect(plan.journeyId).toBe('j1');
    expect(plan.itineraries.map((i) => i.itineraryId)).toEqual(['i1']);
    const [saved] = journeys.savePlanned.mock.calls[0];
    expect(saved.itineraries).toHaveLength(1);
    expect(saved.gtfsVersions).toEqual({ metro: 'v1' });
    expect(saved.constraints).toEqual({
      profileApplied: true,
      stepFreeRequired: true,
      maxSlopePct: 6,
      maxWalkM: 500,
      transferTimeFactor: 2,
    });
  });

  it('sin alternativas no guarda nada', async () => {
    profile.execute.mockRejectedValue(new NotFoundError('sin perfil'));
    planner.plan.mockResolvedValue([]);

    await expect(run()).resolves.toEqual({ stepFree: false, journeyId: null, itineraries: [] });
    expect(journeys.savePlanned).not.toHaveBeenCalled();
  });

  it('un fallo al leer el perfil no se toma como "sin necesidades"', async () => {
    profile.execute.mockRejectedValue(new Error('base caida'));

    await expect(run()).rejects.toThrow('base caida');
    expect(planner.plan).not.toHaveBeenCalled();
  });
});
