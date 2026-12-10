import { ConfigService } from '@nestjs/config';
import { Kafka, logLevel } from 'kafkajs';

/**
 * Cliente Kafka comun a todos los consumidores y productores del monolito.
 * Devuelve null sin KAFKA_BROKERS: los modulos que lo usan se apagan y el resto sigue funcionando.
 */
export function createKafkaClient(config: ConfigService): Kafka | null {
  const brokers = config.get<string>('KAFKA_BROKERS');
  if (!brokers) return null;
  return new Kafka({
    clientId: config.get<string>('KAFKA_CLIENT_ID', 'mobi-backend'),
    brokers: brokers.split(',').map((b) => b.trim()),
    logLevel: logLevel.WARN,
  });
}
