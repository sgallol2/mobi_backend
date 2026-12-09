import { Module } from '@nestjs/common';
import { ConfigModule, ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { validateEnv } from './config/env.validation';
import { HealthModule } from './health/health.module';
import { UsersModule } from './modules/users/users.module';
import { AuthModule } from './modules/auth/auth.module';
import { AccessibilityModule } from './modules/accessibility/accessibility.module';
import { IncidentsModule } from './modules/incidents/incidents.module';
import { TransportMonitoringModule } from './modules/transport-monitoring/transport-monitoring.module';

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
    TransportMonitoringModule,
  ],
})
export class AppModule {}
