import { FreshnessThresholds } from '../domain/value-objects/freshness.vo';

export interface MonitoringSettings extends FreshnessThresholds {
  /** Distancia maxima (m) al trazado para considerar que el bus va sobre el. */
  shapeToleranceM: number;
}

/** Token de inyeccion: parametros de Monitoreo (variables MONITORING_*). */
export const MONITORING_SETTINGS = Symbol('MONITORING_SETTINGS');
