import type { JourneyRepository } from '../ports/journey.repository';
import { EXPIRE_BATCH, ExpireJourneysUseCase } from './expire-journeys.use-case';

describe('ExpireJourneysUseCase', () => {
  const journeys: jest.Mocked<JourneyRepository> = { savePlanned: jest.fn(), expirePlanned: jest.fn() };
  const useCase = new ExpireJourneysUseCase(journeys);

  beforeEach(() => jest.resetAllMocks());

  it('corta 24 horas atras y sigue mientras las tandas salgan llenas', async () => {
    journeys.expirePlanned.mockResolvedValueOnce(EXPIRE_BATCH).mockResolvedValueOnce(3);

    await expect(useCase.execute(new Date('2027-01-02T10:00:00Z'))).resolves.toBe(EXPIRE_BATCH + 3);

    expect(journeys.expirePlanned).toHaveBeenCalledTimes(2);
    expect(journeys.expirePlanned).toHaveBeenCalledWith(new Date('2027-01-01T10:00:00Z'), EXPIRE_BATCH);
  });
});
