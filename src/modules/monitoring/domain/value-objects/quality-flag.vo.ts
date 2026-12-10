/** Banderas que agrega Monitoreo (las de la ingesta llegan en ingestion.quality_flags). */
export const MonitoringFlag = {
  OFF_SHAPE: 'OFF_SHAPE',
  TRIP_NOT_IN_GTFS: 'TRIP_NOT_IN_GTFS',
  ROUTE_NOT_IN_GTFS: 'ROUTE_NOT_IN_GTFS',
  NETWORK_UNAVAILABLE: 'NETWORK_UNAVAILABLE',
} as const;
