// ── External imports ────────────────────────────────────────────────────
import 'reflect-metadata';
import { Logger } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';

// ── Internal imports ────────────────────────────────────────────────────
import { AppModule } from './app.module';
import { configureApp } from './app.setup';
import { parseAppRole } from './config/app-role.config';
import { parseCorsOrigins } from './config/cors.config';

const DEFAULT_PORT = 3000;

async function bootstrap(): Promise<void> {
  const logger = new Logger('Bootstrap');

  const role = parseAppRole(process.env.APP_ROLE);
  const corsOrigins = parseCorsOrigins(process.env.CORS_ORIGINS);
  const port = Number(process.env.PORT ?? DEFAULT_PORT);

  const app = await NestFactory.create(AppModule);

  configureApp(app, role, corsOrigins);
  app.enableShutdownHooks();

  await app.listen(port);

  logger.log(`APP_ROLE=${role}`);
}

bootstrap().catch((error: unknown): void => {
  new Logger('Bootstrap').error('Startup failed', error instanceof Error ? error.stack : String(error));
  process.exit(1);
});
