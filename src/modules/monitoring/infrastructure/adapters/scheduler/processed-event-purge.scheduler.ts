import { Injectable, Logger, OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { parseAppRole, runsBackground } from '../../../../../config/app-role.config';
import { PurgeProcessedEventsUseCase } from '../../../application/use-cases/purge-processed-events.use-case';

export const PURGE_INTERVAL_MS = 24 * 60 * 60_000;

/**
 * Purga processed_event al arrancar y cada dia, solo con APP_ROLE=all o worker. No necesita candado: si dos
 * procesos coinciden durante un reemplazo, borran las mismas filas vencidas.
 */
@Injectable()
export class ProcessedEventPurgeScheduler implements OnApplicationBootstrap, OnApplicationShutdown {
  private readonly log = new Logger(ProcessedEventPurgeScheduler.name);
  private timer: NodeJS.Timeout | null = null;
  private running: Promise<void> | null = null;

  constructor(
    private readonly config: ConfigService,
    private readonly purge: PurgeProcessedEventsUseCase,
  ) {}

  onApplicationBootstrap(): void {
    if (!runsBackground(parseAppRole(this.config.get('APP_ROLE')))) return;
    this.run();
    this.timer = setInterval(() => this.run(), PURGE_INTERVAL_MS);
    this.timer.unref();
  }

  async onApplicationShutdown(): Promise<void> {
    if (this.timer) clearInterval(this.timer);
    await this.running;
  }

  /** Un fallo solo se registra: la purga siguiente borra lo pendiente. */
  private run(): void {
    this.running ??= this.purge
      .execute()
      .then((deleted) => this.log.log(`processed_event: ${deleted} filas vencidas borradas`))
      .catch((e: Error) => this.log.error(`No se pudo purgar processed_event: ${e.message}`))
      .finally(() => {
        this.running = null;
      });
  }
}
