import { Logger, Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { MONITORING_SETTINGS, MonitoringSettings, NETWORK_REFERENCE, VEHICLE_STATE_REPOSITORY } from './application/ports';
import { ProcessVehiclePositionsService } from './application/process-vehicle-positions.service';
import { VehicleQueryService } from './application/vehicle-query.service';
import { DEFAULT_FRESHNESS } from './domain/freshness';
import { ProtoContracts } from './infrastructure/contracts/proto-contracts';
import { MonitoringController } from './infrastructure/http/monitoring.controller';
import { VehiclePositionConsumer } from './infrastructure/kafka/vehicle-position.consumer';
import { GtfsDirectoryReference } from './infrastructure/network/gtfs-directory.reference';
import { ProcessedEventEntity, VehicleStateEntity } from './infrastructure/persistence/vehicle-state.entity';
import { TypeOrmVehicleStateRepository } from './infrastructure/persistence/typeorm-vehicle-state.repository';

const num = (config: ConfigService, key: string, fallback: number) => {
  const v = Number(config.get<string>(key, String(fallback)));
  if (!Number.isFinite(v) || v <= 0) throw new Error(`${key} debe ser un numero positivo`);
  return v;
};

/**
 * Monitoreo del Transporte (seccion 3.3): consume telemetry.vehicle-position, mantiene una fila
 * de estado por vehiculo y expone el estado y un feed GTFS-Realtime.
 *
 * Estructura hexagonal: domain (reglas puras), application (casos de uso y puertos) e
 * infrastructure (Kafka, PostgreSQL, GTFS en disco, HTTP, contratos protobuf).
 */
@Module({
  imports: [TypeOrmModule.forFeature([VehicleStateEntity, ProcessedEventEntity])],
  controllers: [MonitoringController],
  providers: [
    {
      provide: MONITORING_SETTINGS,
      inject: [ConfigService],
      useFactory: (config: ConfigService): MonitoringSettings => ({
        shapeToleranceM: num(config, 'MONITORING_SHAPE_TOLERANCE_M', 50),
        freshS: num(config, 'MONITORING_FRESH_S', DEFAULT_FRESHNESS.freshS),
        staleS: num(config, 'MONITORING_STALE_S', DEFAULT_FRESHNESS.staleS),
      }),
    },
    {
      provide: ProtoContracts,
      inject: [ConfigService],
      useFactory: (config: ConfigService) =>
        new ProtoContracts(config.get<string>('CONTRACTS_PROTO_DIR', 'libs/contracts/proto')),
    },
    {
      provide: NETWORK_REFERENCE,
      inject: [ConfigService],
      useFactory: (config: ConfigService) => {
        const log = new Logger('TransportMonitoringModule');
        const dir = config.get<string>('MONITORING_GTFS_DIR');
        const ref = new GtfsDirectoryReference(dir);
        const cat = ref.current();
        if (cat) log.log(`GTFS cargado desde ${dir}: ${JSON.stringify(cat.summary)}`);
        else log.warn('MONITORING_GTFS_DIR no definido: todas las posiciones quedaran UNMATCHED');
        return ref;
      },
    },
    { provide: VEHICLE_STATE_REPOSITORY, useClass: TypeOrmVehicleStateRepository },
    ProcessVehiclePositionsService,
    VehicleQueryService,
    VehiclePositionConsumer,
  ],
})
export class TransportMonitoringModule {}
