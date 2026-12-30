import { Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { PurgeProcessedEventsUseCase } from '../../../application/use-cases/purge-processed-events.use-case';
import { ProcessedEventPurgeScheduler, PURGE_INTERVAL_MS } from './processed-event-purge.scheduler';

describe('ProcessedEventPurgeScheduler', () => {
  const execute = jest.fn<Promise<number>, []>();
  const schedulerFor = (role: string) =>
    new ProcessedEventPurgeScheduler(new ConfigService({ APP_ROLE: role }), { execute } as unknown as PurgeProcessedEventsUseCase);

  beforeEach(() => {
    jest.useFakeTimers();
    execute.mockReset().mockResolvedValue(0);
    jest.spyOn(Logger.prototype, 'log').mockImplementation();
    jest.spyOn(Logger.prototype, 'error').mockImplementation();
  });
  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  it('api no purga', async () => {
    schedulerFor('api').onApplicationBootstrap();
    await jest.advanceTimersByTimeAsync(PURGE_INTERVAL_MS);
    expect(execute).not.toHaveBeenCalled();
  });

  it('worker purga al arrancar y cada dia, aunque una purga falle, hasta que se apaga', async () => {
    execute.mockRejectedValueOnce(new Error('base no disponible'));
    const scheduler = schedulerFor('worker');
    scheduler.onApplicationBootstrap();
    expect(execute).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(PURGE_INTERVAL_MS);
    expect(execute).toHaveBeenCalledTimes(2);
    await scheduler.onApplicationShutdown();
    await jest.advanceTimersByTimeAsync(PURGE_INTERVAL_MS);
    expect(execute).toHaveBeenCalledTimes(2);
  });
});
