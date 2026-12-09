import { Logger, Module } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { TypeOrmModule } from '@nestjs/typeorm';
import { GtfsDirectoryReference } from './gtfs-catalog';
import { MonitoringController } from './monitoring.controller';
import { MONITORING_SETTINGS, MonitoringSettings, NETWORK_REFERENCE, VEHICLE_STATE_STORE } from './monitoring.types';
import { DEFAULT_FRESHNESS } from './network-match';
import { ProtoContracts } from './proto-contracts';
import { VehiclePositionConsumer } from './vehicle-position.consumer';
import { VehiclePositionsService } from './vehicle-positions.service';
import { ProcessedEventEntity, VehicleStateEntity } from './vehicle-state.entity';
import { VehicleStateRepository } from './vehicle-state.repository';

const num = (config: ConfigService, key: string, fallback: number) => {
  const v = Number(config.get<string>(key, String(fallback)));
  if (!Number.isFinite(v) || v <= 0) throw new Error(`${key} debe ser un numero positivo`);
  return v;
};

/**
 * Monitoreo del Transporte (seccion 3.3): consume telemetry.vehicle-position, mantiene una fila
 * de estado por vehiculo y expone el estado y un feed GTFS-Realtime. Ver README.md.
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
    { provide: VEHICLE_STATE_STORE, useClass: VehicleStateRepository },
    VehiclePositionsService,
    VehiclePositionConsumer,
  ],
})
export class TransportMonitoringModule {}
