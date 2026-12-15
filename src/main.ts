import 'reflect-metadata';
import { Logger } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module';
import { configureApp } from './app.setup';
import { parseAppRole } from './config/app-role';

async function bootstrap() {
  const role = parseAppRole(process.env.APP_ROLE);
  const app = await NestFactory.create(AppModule);
  configureApp(app, role);
  app.enableShutdownHooks();
  await app.listen(process.env.PORT ?? 3000);
  new Logger('Bootstrap').log(`APP_ROLE=${role}`);
}
bootstrap();
