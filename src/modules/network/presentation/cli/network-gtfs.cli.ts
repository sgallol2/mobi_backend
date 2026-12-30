import { parseArgs } from 'util';
import { Injectable } from '@nestjs/common';
import { DomainError } from '../../../../shared/domain/domain-error';
import { ActivateFeedVersionUseCase } from '../../application/use-cases/activate-feed-version.use-case';
import { DiffFeedVersionUseCase } from '../../application/use-cases/diff-feed-version.use-case';
import { ListFeedVersionsUseCase } from '../../application/use-cases/list-feed-versions.use-case';
import { RegisterFeedVersionUseCase } from '../../application/use-cases/register-feed-version.use-case';
import { StageFeedVersionUseCase } from '../../application/use-cases/stage-feed-version.use-case';
import { ValidateFeedVersionUseCase } from '../../application/use-cases/validate-feed-version.use-case';

export const USAGE = `Uso: npm run network:gtfs -- <paso> [opciones]

  registrar  --feed <id> --zip <ruta> [--version <v>] [--sha256 <hash>]
  validar    --feed <id> --version <v>
  preparar   --feed <id> --version <v>
  comparar   --feed <id> --version <v> [--limite <n>]
  activar    --feed <id> --version <v> --aprobado-por <nombre>
  estado     [--feed <id>]`;

/** Para quien automatiza el comando: solo tiene sentido reintentar con ERROR. */
export const ExitCode = { OK: 0, ERROR: 1, USAGE: 2, REJECTED: 3 } as const;

export interface CliResult {
  exitCode: number;
  output: Record<string, unknown>;
}

class UsageError extends Error {}

/** Entrada por linea de comandos de la carga del GTFS. No pregunta nada y responde un objeto JSON. */
@Injectable()
export class NetworkGtfsCli {
  constructor(
    private readonly register: RegisterFeedVersionUseCase,
    private readonly validate: ValidateFeedVersionUseCase,
    private readonly stage: StageFeedVersionUseCase,
    private readonly diff: DiffFeedVersionUseCase,
    private readonly activate: ActivateFeedVersionUseCase,
    private readonly list: ListFeedVersionsUseCase,
  ) {}

  async run(argv: string[]): Promise<CliResult> {
    const step = argv[0] ?? null;
    try {
      const { ok = true, ...result } = await this.execute(argv);
      return { exitCode: ok ? ExitCode.OK : ExitCode.REJECTED, output: { step, ok, ...result } };
    } catch (error) {
      const { message } = error as Error;
      if (error instanceof UsageError) return { exitCode: ExitCode.USAGE, output: { step, ok: false, error: message, usage: USAGE } };
      if (error instanceof DomainError) {
        const exitCode = error.kind === 'unavailable' ? ExitCode.ERROR : ExitCode.REJECTED;
        return { exitCode, output: { step, ok: false, error: message, ...error.details } };
      }
      return { exitCode: ExitCode.ERROR, output: { step, ok: false, error: message } };
    }
  }

  private async execute(argv: string[]): Promise<{ ok?: boolean } & Record<string, unknown>> {
    const [step, ...rest] = argv;
    const options = parseOptions(rest);
    const need = (name: string): string => {
      const value = options[name];
      if (!value) throw new UsageError(`Falta --${name}`);
      return value;
    };
    switch (step) {
      case 'registrar': {
        const { version, created } = await this.register.execute({
          feedId: need('feed'),
          sourceUri: need('zip').replace(/\\/g, '/'),
          version: options.version,
          expectedChecksum: options.sha256,
        });
        return { created, ...version };
      }
      case 'validar': {
        const feed = need('feed');
        const version = need('version');
        const { status, issues } = await this.validate.execute(feed, version);
        return { ok: status !== 'FAILED', feed, version, status, issues };
      }
      case 'preparar': {
        const feed = need('feed');
        const version = need('version');
        return { feed, version, staged: await this.stage.execute(feed, version) };
      }
      case 'comparar': {
        const feed = need('feed');
        const version = need('version');
        const limit = options.limite;
        if (limit !== undefined && !/^\d+$/.test(limit)) throw new UsageError('--limite debe ser un numero');
        const result = await this.diff.execute(feed, version, limit === undefined ? undefined : Number(limit));
        return { ok: result.repeatedIds.length === 0, feed, version, ...result };
      }
      case 'activar': {
        const feed = need('feed');
        const version = need('version');
        return { feed, version, ...(await this.activate.execute(feed, version, need('aprobado-por'))) };
      }
      case 'estado':
        return { versions: await this.list.execute(options.feed) };
      default:
        throw new UsageError(step ? `Paso desconocido: ${step}` : 'Falta el paso');
    }
  }
}

function parseOptions(args: string[]): Record<string, string | undefined> {
  const string = { type: 'string' } as const;
  try {
    return parseArgs({
      args,
      options: { feed: string, zip: string, version: string, sha256: string, limite: string, 'aprobado-por': string },
    }).values;
  } catch (error) {
    throw new UsageError((error as Error).message);
  }
}
