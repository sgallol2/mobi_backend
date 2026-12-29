import 'dotenv/config';
import 'reflect-metadata';
import { NestFactory } from '@nestjs/core';
import { NetworkGtfsModule } from './network-gtfs.module';
import { ExitCode, NetworkGtfsCli } from '../modules/network/presentation/cli/network-gtfs.cli';

/**
 * Carga del GTFS estatico en la base, paso a paso (docs/motor-rutas-gtfs.md, seccion 1.1).
 * Local: npm run network:gtfs -- <paso> ...    Imagen del backend: node dist/cli/network-gtfs <paso> ...
 */
function print(output: Record<string, unknown>): void {
  // En una sola linea fuera de la terminal: Airflow toma la ultima linea de la salida.
  process.stdout.write(`${JSON.stringify(output, null, process.stdout.isTTY ? 2 : undefined)}\n`);
}

async function main(): Promise<void> {
  if (!process.env.DATABASE_URL) {
    print({ ok: false, error: 'Falta DATABASE_URL (entorno o .env)' });
    process.exitCode = ExitCode.USAGE;
    return;
  }
  const app = await NestFactory.createApplicationContext(NetworkGtfsModule, { logger: false, abortOnError: false });
  try {
    const { exitCode, output } = await app.get(NetworkGtfsCli).run(process.argv.slice(2));
    print(output);
    process.exitCode = exitCode;
  } finally {
    await app.close();
  }
}

main().catch((error: Error) => {
  print({ ok: false, error: error.message });
  process.exitCode = ExitCode.ERROR;
});
