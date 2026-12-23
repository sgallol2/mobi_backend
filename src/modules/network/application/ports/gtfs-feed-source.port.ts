import { NetworkCatalog } from '../../domain/entities/network-catalog.entity';

/**
 * Puerto de salida: de donde sale el GTFS estatico vigente. Hoy, un directorio en disco;
 * despues, las tablas del esquema network (docs/motor-rutas-gtfs.md, seccion 1.1).
 */
export interface GtfsFeedSource {
  /** Catalogo vigente, o null si no hay GTFS configurado. */
  current(): NetworkCatalog | null;
}

export const GTFS_FEED_SOURCE = Symbol('GTFS_FEED_SOURCE');
