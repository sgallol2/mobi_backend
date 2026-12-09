import { INestApplication, ValidationPipe } from '@nestjs/common';

/** Configuracion compartida entre main.ts y las pruebas e2e. */
export function configureApp(app: INestApplication): void {
  app.useGlobalPipes(
    new ValidationPipe({
      whitelist: true, // descarta campos desconocidos...
      forbidNonWhitelisted: true, // ...y los rechaza: ningun DTO puede escribir "role" por accidente
      transform: true,
    }),
  );
}
