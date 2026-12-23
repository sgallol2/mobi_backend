import { Module } from '@nestjs/common';
import { APP_FILTER } from '@nestjs/core';
import { ConfigModule, ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { validateEnv } from './config/env.validation';
import { DomainErrorFilter } from './shared/presentation/domain-error.filter';
import { HealthModule } from './health/health.module';
import { UsersModule } from './modules/users/users.module';
import { AuthModule } from './modules/auth/auth.module';
import { AccessibilityModule } from './modules/accessibility/accessibility.module';
import { IncidentsModule } from './modules/incidents/incidents.module';
import { JourneysModule } from './modules/journeys/journeys.module';
import { MonitoringModule } from './modules/monitoring/monitoring.module';
import { NetworkModule } from './modules/network/network.module';
import { TransportModule } from './modules/transport/transport.module';

@Module({
  imports: [
    ConfigModule.forRoot({ isGlobal: true, validate: validateEnv }),
    TypeOrmModule.forRootAsync({
      inject: [ConfigService],
      useFactory: (config: ConfigService) => ({
        type: 'postgres' as const,
        url: config.getOrThrow<string>('DATABASE_URL'),
        autoLoadEntities: true,
        synchronize: false, // el esquema solo cambia con migraciones
      }),
    }),
    HealthModule,
    UsersModule,
    AuthModule,
    AccessibilityModule,
    IncidentsModule,
    NetworkModule,
    TransportModule,
    MonitoringModule,
    JourneysModule,
  ],
  providers: [{ provide: APP_FILTER, useClass: DomainErrorFilter }],
})
export class AppModule {}
