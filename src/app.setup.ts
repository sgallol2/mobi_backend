import { INestApplication, ValidationPipe } from '@nestjs/common';
import type { NextFunction, Request, Response } from 'express';
import { AppRole, servesHttp } from './config/app-role';

/** Ruta que todos los roles exponen (health check del ALB y de Docker). */
export const HEALTH_PATH = '/health';

/** Configuracion compartida entre main.ts y las pruebas e2e. */
export function configureApp(app: INestApplication, role: AppRole = 'all'): void {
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
