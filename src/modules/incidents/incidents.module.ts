import { Module } from '@nestjs/common';

/**
 * Modulo de incidentes (reportes ciudadanos). Frontera reservada: todavia sin
 * logica. Cuando se implemente debe consultar usuarios solo por user_id, a
 * traves de los casos de uso que exporta UsersModule, no de
 * sus entidades.
 */
@Module({})
export class IncidentsModule {}
