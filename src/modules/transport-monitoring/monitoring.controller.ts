import { Controller, Get, Header, NotFoundException, Param, Query, StreamableFile } from '@nestjs/common';
import { Public } from '../auth/decorators/public.decorator';
import { Roles } from '../auth/decorators/roles.decorator';
import { Role } from '../users/role.enum';
import { VehicleQueryDto } from './dto/vehicle-query.dto';
import { VehicleState } from './monitoring.types';
import { buildVehiclePositionsFeed, encodeFeed, ProtoContracts } from './proto-contracts';
import { VehiclePositionsService } from './vehicle-positions.service';

function toDto(s: VehicleState) {
  return {
    vehicleKey: s.vehicleKey,
    label: s.label,
    wheelchairAccessible: s.wheelchairAccessible,
    routeId: s.routeId,
    directionId: s.directionId,
    tripId: s.tripId,
    tripStartDate: s.tripStartDate,
    tripStartTime: s.tripStartTime,
    matchStatus: s.matchStatus,
    matchConfidence: s.matchConfidence,
    shapeDistanceM: s.shapeDistanceM,
    lat: s.lat,
    lon: s.lon,
    speedMps: s.speedMps,
    eventTs: s.eventTs,
    lastSeenAt: s.lastSeenAt,
    freshnessStatus: s.freshnessStatus,
    sourceMode: s.sourceMode,
    qualityFlags: s.qualityFlags,
    gtfsVersion: s.gtfsVersion,
  };
}

@Controller('monitoring')
export class MonitoringController {
  constructor(
    private readonly positions: VehiclePositionsService,
    private readonly contracts: ProtoContracts,
  ) {}

  /** Estado operacional de la flota (personal de operacion). */
  @Roles(Role.Admin, Role.Reviewer)
  @Get('vehicles')
  async vehicles(@Query() q: VehicleQueryDto) {
    return (await this.positions.list(q)).map(toDto);
  }

  @Roles(Role.Admin, Role.Reviewer)
  @Get('vehicles/:vehicleKey')
  async vehicle(@Param('vehicleKey') vehicleKey: string) {
    const s = await this.positions.get(vehicleKey);
    if (!s) throw new NotFoundException();
    return toDto(s);
  }

  /**
   * Feed GTFS-Realtime de posiciones (FULL_DATASET) para el motor de planificacion. Publico, como
   * los feeds GTFS-RT de las agencias: solo expone posicion, ruta y accesibilidad del vehiculo.
   */
  @Public()
  @Get('gtfs-rt/vehicle-positions')
  @Header('Content-Type', 'application/x-protobuf')
  @Header('Cache-Control', 'no-cache')
  async feed() {
    const now = new Date();
    const feed = buildVehiclePositionsFeed(await this.positions.forRealtimeFeed(now), now);
    return new StreamableFile(Buffer.from(encodeFeed(this.contracts, feed)));
  }

  /** El mismo feed en JSON, para revisarlo sin herramientas de protobuf. */
  @Public()
  @Get('gtfs-rt/vehicle-positions.json')
  async feedJson() {
    const now = new Date();
    return buildVehiclePositionsFeed(await this.positions.forRealtimeFeed(now), now);
  }
}
