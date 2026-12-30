import { Injectable, Logger, OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { parseAppRole, runsBackground } from '../../../../../config/app-role.config';
import { ExpireJourneysUseCase } from '../../../application/use-cases/expire-journeys.use-case';

export const EXPIRY_EVERY_MS = 60 * 60 * 1000;

/**
 * Adaptador de entrada: expira los viajes sin iniciar al arrancar y cada hora. Solo con APP_ROLE=all o worker.
 * Si falla, se reintenta en la siguiente vuelta.
 */
@Injectable()
export class JourneyExpiryScheduler implements OnApplicationBootstrap, OnApplicationShutdown {
  private readonly log = new Logger(JourneyExpiryScheduler.name);
  private timer: NodeJS.Timeout | null = null;
  private running: Promise<void> | null = null;

  constructor(
    private readonly config: ConfigService,
    private readonly expireJourneys: ExpireJourneysUseCase,
  ) {}

  onApplicationBootstrap(): void {
    if (!runsBackground(parseAppRole(this.config.get('APP_ROLE')))) return;
    this.timer = setInterval(() => this.run(), EXPIRY_EVERY_MS);
    this.run();
  }

  async onApplicationShutdown(): Promise<void> {
    if (this.timer) clearInterval(this.timer);
    await this.running;
  }

  private run(): void {
    this.running ??= this.expireJourneys
      .execute()
      .then((n) => {
        if (n) this.log.log(`${n} viajes sin iniciar expirados`);
      })
      .catch((error: unknown) => {
        this.log.error('No se pudieron expirar los viajes', error instanceof Error ? error.stack : String(error));
      })
      .finally(() => {
        this.running = null;
      });
  }
}
