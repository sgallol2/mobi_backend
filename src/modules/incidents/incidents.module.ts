import { Module } from '@nestjs/common';

/**
 * Modulo de incidentes (reportes ciudadanos). Frontera reservada: todavia sin
 * logica. Cuando se implemente debe consultar usuarios solo por user_id, a
 * traves de la interfaz publica del modulo de usuarios (UsersService), no de
 * sus entidades.
 */
@Module({})
export class IncidentsModule {}
