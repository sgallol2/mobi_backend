import { Injectable, Logger, OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Consumer, EachBatchPayload } from 'kafkajs';
import { parseAppRole, runsBackground } from '../../../../../config/app-role.config';
import { createKafkaClient } from '../../../../../shared/infrastructure/adapters/kafka/kafka-client.factory';
import { ProtoContracts } from '../../../../../shared/infrastructure/adapters/protobuf/proto-contracts';
import { ProcessVehiclePositionsUseCase } from '../../../application/use-cases/process-vehicle-positions.use-case';
import { VehiclePositionEvent } from '../../../domain/value-objects/vehicle-position-event.vo';
import { decodeVehiclePosition, InvalidEventError } from '../protobuf/vehicle-position.decoder';

/**
 * Adaptador de entrada: consumidor del topic telemetry.vehicle-position.
 *
 * - Procesa por lotes de particion; el offset se confirma solo despues de guardar el lote.
 *   Si falla, kafkajs reentrega el lote y processed_event descarta lo ya aplicado.
 * - Un mensaje que no cumple el contrato se registra y se salta (no bloquea la particion).
 * - Sin KAFKA_BROKERS el consumidor no arranca (el resto del backend funciona igual).
 * - Solo arranca con APP_ROLE=all o worker; las replicas api no se unen al consumer group.
 */
@Injectable()
export class VehiclePositionConsumer implements OnApplicationBootstrap, OnApplicationShutdown {
  private readonly log = new Logger(VehiclePositionConsumer.name);
  private consumer: Consumer | null = null;

  constructor(
    private readonly config: ConfigService,
    private readonly contracts: ProtoContracts,
    private readonly processPositions: ProcessVehiclePositionsUseCase,
  ) {}

  async onApplicationBootstrap(): Promise<void> {
    const role = parseAppRole(this.config.get('APP_ROLE'));
    if (!runsBackground(role)) {
      this.log.log(`APP_ROLE=${role}: el consumidor de telemetria corre en el proceso worker`);
      return;
    }
    const kafka = createKafkaClient(this.config);
    if (!kafka) {
      this.log.warn('KAFKA_BROKERS no definido: el consumidor de telemetria no se inicia');
      return;
    }
    const topic = this.config.get<string>('MONITORING_TOPIC', 'telemetry.vehicle-position');
    // El grupo conserva su nombre historico: cambiarlo haria releer el topic desde cero.
    this.consumer = kafka.consumer({
      groupId: this.config.get<string>('MONITORING_CONSUMER_GROUP', 'transport-monitoring'),
    });
    await this.consumer.connect();
    await this.consumer.subscribe({
      topic,
      fromBeginning: this.config.get<string>('MONITORING_FROM_BEGINNING', 'false') === 'true',
    });
    await this.consumer.run({
      autoCommit: true,
      eachBatchAutoResolve: false,
      eachBatch: (payload: EachBatchPayload) => this.onBatch(payload),
    });
    this.log.log(`Consumiendo ${topic} desde ${this.config.get<string>('KAFKA_BROKERS')}`);
  }

  async onBatch({ batch, resolveOffset, heartbeat, commitOffsetsIfNecessary }: EachBatchPayload): Promise<void> {
    const events: VehiclePositionEvent[] = [];
    let invalid = 0;
    for (const m of batch.messages) {
      if (!m.value) continue;
      try {
        events.push(decodeVehiclePosition(this.contracts, m.value, batch.topic));
      } catch (e) {
        if (!(e instanceof InvalidEventError)) throw e;
        invalid++;
        this.log.warn(`Mensaje descartado (${batch.topic}/${batch.partition}@${m.offset}): ${e.message}`);
      }
    }
    const r = await this.processPositions.execute(events); // si lanza, el lote se reentrega
    const last = batch.messages[batch.messages.length - 1];
    if (last) resolveOffset(last.offset);
    await commitOffsetsIfNecessary();
    await heartbeat();
    this.log.debug(
      `p${batch.partition}: ${batch.messages.length} msgs, aplicados ${r.applied}, duplicados ${r.duplicates}, ` +
        `viejos ${r.stale}, rechazados ${r.rejected + invalid}`,
    );
  }

  async onApplicationShutdown(): Promise<void> {
    await this.consumer?.disconnect();
  }
}
