import { ConfigService } from '@nestjs/config';
import { createKafkaClient } from '../../../../../shared/infrastructure/adapters/kafka/kafka-client.factory';
import { ProtoContracts } from '../../../../../shared/infrastructure/adapters/protobuf/proto-contracts';
import { ProcessVehiclePositionsUseCase } from '../../../application/use-cases/process-vehicle-positions.use-case';
import { VehiclePositionConsumer } from './vehicle-position.consumer';

jest.mock('../../../../../shared/infrastructure/adapters/kafka/kafka-client.factory', () => ({
  createKafkaClient: jest.fn(() => null), // null: no intenta conectarse a un broker
}));

describe('VehiclePositionConsumer segun APP_ROLE', () => {
  const consumerFor = (env: Record<string, string>) =>
    new VehiclePositionConsumer(
      new ConfigService({ KAFKA_BROKERS: 'localhost:9092', ...env }),
      {} as ProtoContracts,
      {} as ProcessVehiclePositionsUseCase,
    );

  beforeEach(() => jest.mocked(createKafkaClient).mockClear());

  it('api no se une al consumer group', async () => {
    await consumerFor({ APP_ROLE: 'api' }).onApplicationBootstrap();
    expect(createKafkaClient).not.toHaveBeenCalled();
  });

  it.each<Record<string, string>>([{ APP_ROLE: 'worker' }, { APP_ROLE: 'all' }, {}])('%p arranca el consumidor', async (env) => {
    await consumerFor(env).onApplicationBootstrap();
    expect(createKafkaClient).toHaveBeenCalledTimes(1);
  });
});
