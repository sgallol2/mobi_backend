import { Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { ProtoContracts } from '../../shared/infrastructure/adapters/protobuf/proto-contracts';
import { NetworkModule } from '../network/network.module';
import { MONITORING_SETTINGS, MonitoringSettings } from './application/monitoring-settings.token';
import { FEED_ENCODER } from './application/ports/feed-encoder.port';
import { NETWORK_CATALOG } from './application/ports/network-catalog.port';
import { VEHICLE_STATE_REPOSITORY } from './application/ports/vehicle-state.repository';
import { GetVehiclePositionsFeedUseCase } from './application/use-cases/get-vehicle-positions-feed.use-case';
import { GetVehicleStateUseCase } from './application/use-cases/get-vehicle-state.use-case';
import { ListVehicleStatesUseCase } from './application/use-cases/list-vehicle-states.use-case';
import { PurgeProcessedEventsUseCase } from './application/use-cases/purge-processed-events.use-case';
import { ProcessVehiclePositionsUseCase } from './application/use-cases/process-vehicle-positions.use-case';
import { DEFAULT_FRESHNESS } from './domain/value-objects/freshness.vo';
import { ProcessedEventPurgeScheduler } from './infrastructure/adapters/scheduler/processed-event-purge.scheduler';
import { VehiclePositionConsumer } from './infrastructure/adapters/kafka/vehicle-position.consumer';
import { NetworkModuleCatalogAdapter } from './infrastructure/adapters/network/network-module-catalog.adapter';
import { ProtobufFeedEncoder } from './infrastructure/adapters/protobuf/protobuf-feed.encoder';
import { ProcessedEventOrmEntity } from './infrastructure/adapters/typeorm/processed-event.orm-entity';
import { TypeOrmVehicleStateRepository } from './infrastructure/adapters/typeorm/typeorm-vehicle-state.repository';
import { VehicleStateOrmEntity } from './infrastructure/adapters/typeorm/vehicle-state.orm-entity';
import { MonitoringController } from './presentation/monitoring.controller';

/**
 * Monitoreo del Transporte (seccion 3.3): consume telemetry.vehicle-position, mantiene una fila
 * de estado por vehiculo y expone el estado y un feed GTFS-Realtime. Ver README.md.
 */
@Module({
  imports: [TypeOrmModule.forFeature([VehicleStateOrmEntity, ProcessedEventOrmEntity]), NetworkModule],
  controllers: [MonitoringController],
  providers: [
    // configuracion (validada en config/env.validation.ts)
    {
      provide: MONITORING_SETTINGS,
      inject: [ConfigService],
      useFactory: (config: ConfigService): MonitoringSettings => ({
        shapeToleranceM: Number(config.get('MONITORING_SHAPE_TOLERANCE_M', 50)),
        freshS: Number(config.get('MONITORING_FRESH_S', DEFAULT_FRESHNESS.freshS)),
        staleS: Number(config.get('MONITORING_STALE_S', DEFAULT_FRESHNESS.staleS)),
      }),
    },
    {
      provide: ProtoContracts,
      inject: [ConfigService],
      useFactory: (config: ConfigService) =>
        new ProtoContracts(config.get<string>('CONTRACTS_PROTO_DIR', 'libs/contracts/proto')),
    },
    // puerto -> adaptador
    { provide: VEHICLE_STATE_REPOSITORY, useClass: TypeOrmVehicleStateRepository },
    { provide: NETWORK_CATALOG, useClass: NetworkModuleCatalogAdapter },
    { provide: FEED_ENCODER, inject: [ProtoContracts], useFactory: (c: ProtoContracts) => new ProtobufFeedEncoder(c) },
    // casos de uso
    ProcessVehiclePositionsUseCase,
    ListVehicleStatesUseCase,
    GetVehicleStateUseCase,
    GetVehiclePositionsFeedUseCase,
    PurgeProcessedEventsUseCase,
    // adaptador de entrada (Kafka)
    VehiclePositionConsumer,
    // tarea programada
    ProcessedEventPurgeScheduler,
  ],
})
export class MonitoringModule {}
