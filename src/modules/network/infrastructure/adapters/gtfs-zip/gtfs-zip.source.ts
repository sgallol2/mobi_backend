import { createHash } from 'crypto';
import { readFile } from 'fs/promises';
import type { Readable } from 'stream';
import * as yauzl from 'yauzl';
import { NotFoundError, UnprocessableError } from '../../../../../shared/domain/domain-error';
import type { GtfsArchive, GtfsArchiveSource } from '../../../application/ports/gtfs-archive.port';
import type { GtfsRow } from '../../../domain/entities/network-feed.entity';
import { parseCsvColumns } from '../gtfs-directory/csv-parser';

class GtfsZip implements GtfsArchive {
  readonly files: ReadonlySet<string>;

  constructor(
    readonly checksum: string,
    private readonly zip: yauzl.ZipFile,
    private readonly entries: ReadonlyMap<string, yauzl.Entry>,
  ) {
    this.files = new Set(entries.keys());
  }

  async *rows(file: string, columns: readonly string[]): AsyncGenerator<GtfsRow> {
    const entry = this.entries.get(file);
    if (!entry) return;
    const stream = await new Promise<Readable>((resolve, reject) =>
      this.zip.openReadStream(entry, (error, s) => (error ? reject(error) : resolve(s))),
    );
    yield* parseCsvColumns(stream, columns);
  }
}

/**
 * Lee gtfs.zip del disco. El zip comprimido (hasta unos MB) queda en memoria; sus archivos se
 * descomprimen por partes.
 */
export class GtfsZipSource implements GtfsArchiveSource {
  async open(uri: string): Promise<GtfsArchive> {
    const content = await readFile(uri).catch((error: NodeJS.ErrnoException) => {
      if (error.code === 'ENOENT') throw new NotFoundError('No existe el zip', { uri });
      throw error;
    });
    const checksum = createHash('sha256').update(content).digest('hex');
    try {
      const zip = await new Promise<yauzl.ZipFile>((resolve, reject) =>
        yauzl.fromBuffer(content, { lazyEntries: true, autoClose: false }, (error, z) => (error ? reject(error) : resolve(z))),
      );
      const entries = await new Promise<Map<string, yauzl.Entry>>((resolve, reject) => {
        const found = new Map<string, yauzl.Entry>();
        zip.on('entry', (entry: yauzl.Entry) => {
          found.set(entry.fileName, entry);
          zip.readEntry();
        });
        zip.on('end', () => resolve(found));
        zip.on('error', reject);
        zip.readEntry();
      });
      return new GtfsZip(checksum, zip, entries);
    } catch (error) {
      throw new UnprocessableError('El archivo no es un zip valido', { uri, reason: (error as Error).message });
    }
  }
}
