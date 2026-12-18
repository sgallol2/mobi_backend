import { INestApplication, ValidationPipe } from '@nestjs/common';
import type { NextFunction, Request, Response } from 'express';
import { AppRole, servesHttp } from './config/app-role';

/** Ruta que todos los roles exponen (health check del ALB y de Docker). */
export const HEALTH_PATH = '/health';

/**
 * Origenes web autorizados (CORS), separados por coma. Vacio = sin CORS: la app movil nativa no lo
 * necesita; solo los clientes web (vista web de Expo, panel admin) desde otro origen.
 */
export function parseCorsOrigins(value: string | undefined): string[] {
  return (value ?? '')
    .split(',')
    .map((o) => o.trim().replace(/\/$/, ''))
    .filter(Boolean);
}

/** Configuracion compartida entre main.ts y las pruebas e2e. */
export function configureApp(app: INestApplication, role: AppRole = 'all', corsOrigins: string[] = []): void {
  if (corsOrigins.length > 0) app.enableCors({ origin: corsOrigins });
  if (!servesHttp(role)) {
    // El worker no recibe trafico del ALB: solo responde /health, el resto es 404.
    app.use((req: Request, res: Response, next: NextFunction) => {
      if (req.path === HEALTH_PATH) return next();
      res.status(404).json({ statusCode: 404, message: `APP_ROLE=${role} solo expone ${HEALTH_PATH}` });
    });
  }
  app.useGlobalPipes(
    new ValidationPipe({
      whitelist: true, // descarta campos desconocidos...
      forbidNonWhitelisted: true, // ...y los rechaza: ningun DTO puede escribir "role" por accidente
      transform: true,
    }),
  );
}
