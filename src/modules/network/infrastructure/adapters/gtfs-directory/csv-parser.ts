import { closeSync, openSync, readSync } from 'fs';
import { StringDecoder } from 'string_decoder';

/**
 * CSV de GTFS (RFC 4180: comillas dobles, comas y saltos de linea dentro de campos), por trozos: el
 * texto puede cortarse en cualquier caracter.
 */
class CsvSplitter {
  private row: string[] = [];
  private field = '';
  private quoted = false;
  /** Comilla dentro de un campo entre comillas: cierra el campo o escapa a la siguiente. */
  private quotePending = false;
  private skipLineFeed = false;
  private atStart = true;

  constructor(private readonly onRow: (fields: string[]) => void) {}

  push(chunk: string): void {
    let i = 0;
    if (this.atStart && chunk.length) {
      this.atStart = false;
      if (chunk.charCodeAt(0) === 0xfeff) i = 1; // BOM
    }
    for (; i < chunk.length; i++) {
      const c = chunk[i];
      if (this.quotePending) {
        this.quotePending = false;
        if (c === '"') { this.field += '"'; continue; }
        this.quoted = false;
      }
      if (this.skipLineFeed) {
        this.skipLineFeed = false;
        if (c === '\n') continue;
      }
      if (this.quoted) {
        if (c === '"') this.quotePending = true;
        else this.field += c;
      } else if (c === '"') this.quoted = true;
      else if (c === ',') { this.row.push(this.field); this.field = ''; }
      else if (c === '\n' || c === '\r') {
        this.skipLineFeed = c === '\r';
        this.endRow();
      } else this.field += c;
    }
  }

  end(): void {
    if (this.field !== '' || this.row.length) this.endRow();
  }

  private endRow(): void {
    this.row.push(this.field);
    this.field = '';
    if (this.row.some((x) => x !== '')) this.onRow(this.row);
    this.row = [];
  }
}

export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  const splitter = new CsvSplitter((r) => rows.push(r));
  splitter.push(text);
  splitter.end();
  const [header, ...data] = rows;
  if (!header) return [];
  const keys = header.map((h) => h.trim());
  return data.map((r) => Object.fromEntries(keys.map((k, i) => [k, (r[i] ?? '').trim()])));
}

/** Arma filas con solo `columns` a partir de trozos de texto de un CSV. */
class ColumnReader {
  private positions: number[] | null = null;
  private pending: Record<string, string>[] = [];
  private readonly splitter = new CsvSplitter((fields) => this.add(fields));

  constructor(private readonly columns: readonly string[]) {}

  /** Filas completas hasta este trozo. */
  push(text: string): Record<string, string>[] {
    this.splitter.push(text);
    return this.take();
  }

  end(): Record<string, string>[] {
    this.splitter.end();
    return this.take();
  }

  private add(fields: string[]): void {
    if (!this.positions) {
      const header = fields.map((h) => h.trim());
      this.positions = this.columns.map((c) => header.indexOf(c));
      return;
    }
    const row: Record<string, string> = {};
    for (let i = 0; i < this.columns.length; i++) row[this.columns[i]] = (fields[this.positions[i]] ?? '').trim();
    this.pending.push(row);
  }

  private take(): Record<string, string>[] {
    const rows = this.pending;
    this.pending = [];
    return rows;
  }
}

/**
 * Recorre un CSV en disco sin cargarlo entero y entrega de cada fila solo `columns`. Para archivos
 * grandes como stop_times.txt.
 */
export function* readCsvColumns(
  path: string,
  columns: readonly string[],
  chunkBytes = 64 * 1024,
): Generator<Record<string, string>> {
  const reader = new ColumnReader(columns);
  const decoder = new StringDecoder('utf8');
  const buffer = Buffer.alloc(chunkBytes);
  const file = openSync(path, 'r');
  try {
    let bytes: number;
    while ((bytes = readSync(file, buffer, 0, chunkBytes, null)) > 0) {
      yield* reader.push(decoder.write(buffer.subarray(0, bytes)));
    }
    yield* reader.push(decoder.end());
    yield* reader.end();
  } finally {
    closeSync(file);
  }
}

/** Como readCsvColumns, pero de un flujo de bytes (p. ej. un archivo dentro de un zip). */
export async function* parseCsvColumns(
  chunks: AsyncIterable<Buffer>,
  columns: readonly string[],
): AsyncGenerator<Record<string, string>> {
  const reader = new ColumnReader(columns);
  const decoder = new StringDecoder('utf8');
  for await (const chunk of chunks) yield* reader.push(decoder.write(chunk));
  yield* reader.push(decoder.end());
  yield* reader.end();
}
