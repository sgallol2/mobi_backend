import { NotFoundError } from '../../../../shared/domain/domain-error';
import type { GetAccessibilityProfileUseCase } from '../../../accessibility/application/use-cases/get-accessibility-profile.use-case';
import type { Accessibility, CandidateItinerary, CandidateLeg } from '../../domain/entities/itinerary.entity';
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
  const useCase = new PlanJourneyUseCase(planner, profile as unknown as GetAccessibilityProfileUseCase);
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

  it('un fallo al leer el perfil no se toma como "sin necesidades"', async () => {
    profile.execute.mockRejectedValue(new Error('base caida'));

    await expect(run()).rejects.toThrow('base caida');
    expect(planner.plan).not.toHaveBeenCalled();
  });
});
