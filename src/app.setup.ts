// ── External imports ────────────────────────────────────────────────────
import { INestApplication, ValidationPipe } from '@nestjs/common';
import compression from 'compression';
import type { NextFunction, Request, Response } from 'express';

// ── Internal imports ────────────────────────────────────────────────────
import { AppRole, servesHttp } from './config/app-role.config';

/** Route exposed by every role (ALB and Docker health check). */
export const HEALTH_PATH = '/health';

/** Configuration shared between main.ts and the e2e tests. */
export function configureApp(app: INestApplication, role: AppRole = 'all', corsOrigins: string[] = []): void {
  // CORS configuration
  if (corsOrigins.length > 0) app.enableCors({ origin: corsOrigins });

  // Role restriction: the worker receives no ALB traffic, it only answers /health (the rest is 404)
  if (!servesHttp(role)) {
    app.use((req: Request, res: Response, next: NextFunction): void => {
      if (req.path === HEALTH_PATH) return next();
      res.status(404).json({ statusCode: 404, message: `APP_ROLE=${role} only exposes ${HEALTH_PATH}` });
    });
  }

  // Network GeoJSON shrinks to about a sixth of its size when compressed
  app.use('/network', compression());

  // Global validation pipe
  app.useGlobalPipes(
    new ValidationPipe({
      whitelist: true,
      forbidNonWhitelisted: true,
      transform: true,
    }),
  );
}
