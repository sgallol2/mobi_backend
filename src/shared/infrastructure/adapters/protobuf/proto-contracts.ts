import { existsSync } from 'fs';
import { isAbsolute, join, resolve } from 'path';
import * as protobuf from 'protobufjs';

/**
 * Contratos publicados (libs/contracts/proto) cargados en tiempo de ejecucion con protobufjs:
 * el mismo .proto que usa la ingesta en Python, sin codigo generado que mantener sincronizado.
 */
export class ProtoContracts {
  readonly envelope: protobuf.Type;
  readonly feedMessage: protobuf.Type;

  constructor(protoDir: string) {
    const dir = resolve(protoDir);
    const root = new protobuf.Root();
    // Imports relativos a la carpeta de contratos; google/protobuf/* los resuelve protobufjs.
    root.resolvePath = (_origin: string, target: string) =>
      isAbsolute(target) || target.startsWith('google/protobuf/') ? target : join(dir, target);
    const entry = join(dir, 'mobi/events/v1/envelope.proto');
    if (!existsSync(entry)) throw new Error(`No se encuentra el contrato ${entry}`);
    root.loadSync(entry, { keepCase: false });
    root.resolveAll();
    this.envelope = root.lookupType('mobi.events.v1.EventEnvelope');
    this.feedMessage = root.lookupType('transit_realtime.FeedMessage');
  }
}
