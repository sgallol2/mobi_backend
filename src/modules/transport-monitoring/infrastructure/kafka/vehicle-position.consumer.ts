import { Injectable, Logger, OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Consumer, EachBatchPayload, Kafka, logLevel } from 'kafkajs';
import { ProcessVehiclePositionsService } from '../../application/process-vehicle-positions.service';
import { VehiclePositionEvent } from '../../domain/vehicle-state';
import { decodeVehiclePosition, InvalidEventError, ProtoContracts } from '../contracts/proto-contracts';

/**
 * Adaptador de entrada: consumidor del topic telemetry.vehicle-position.
 *
 * - Procesa por lotes de particion; el offset se confirma solo despues de guardar el lote.
 *   Si falla, kafkajs reentrega el lote y processed_event descarta lo ya aplicado.
 * - Un mensaje que no cumple el contrato se registra y se salta (no bloquea la particion).
 * - Sin KAFKA_BROKERS el consumidor no arranca (el resto del backend funciona igual).
 */
@Injectable()
export class VehiclePositionConsumer implements OnApplicationBootstrap, OnApplicationShutdown {
  private readonly log = new Logger(VehiclePositionConsumer.name);
  private consumer: Consumer | null = null;

  constructor(
    private readonly config: ConfigService,
    private readonly contracts: ProtoContracts,
    private readonly process: ProcessVehiclePositionsService,
  ) {}

  async onApplicationBootstrap(): Promise<void> {
    const brokers = this.config.get<string>('KAFKA_BROKERS');
    if (!brokers) {
      this.log.warn('KAFKA_BROKERS no definido: el consumidor de telemetria no se inicia');
      return;
    }
    const topic = this.config.get<string>('MONITORING_TOPIC', 'telemetry.vehicle-position');
    const kafka = new Kafka({
      clientId: this.config.get<string>('KAFKA_CLIENT_ID', 'mobi-backend'),
      brokers: brokers.split(',').map((b) => b.trim()),
      logLevel: logLevel.WARN,
    });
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
      eachBatch: (payload) => this.onBatch(payload),
    });
    this.log.log(`Consumiendo ${topic} desde ${brokers}`);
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
    const r = await this.process.handle(events); // si lanza, el lote se reentrega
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
