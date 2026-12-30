import type { GtfsRow } from '../../domain/entities/network-feed.entity';

/** Un gtfs.zip abierto. */
export interface GtfsArchive {
  /** SHA-256 del zip, en hexadecimal. */
  readonly checksum: string;
  readonly files: ReadonlySet<string>;
  /** Filas de un archivo, solo con esas columnas y sin cargarlo entero. Vacio si no existe. */
  rows(file: string, columns: readonly string[]): AsyncIterable<GtfsRow>;
}

/** De donde salen los zips: el disco en local; S3 cuando la carga corra en AWS. */
export interface GtfsArchiveSource {
  /** @throws NotFoundError si no existe; UnprocessableError si no es un zip */
  open(uri: string): Promise<GtfsArchive>;
}

export const GTFS_ARCHIVE_SOURCE = Symbol('GTFS_ARCHIVE_SOURCE');
