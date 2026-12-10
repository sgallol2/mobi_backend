import { Controller, Get, Header, Param, Query, StreamableFile } from '@nestjs/common';
import { Public } from '../../auth/presentation/decorators/public.decorator';
import { Roles } from '../../auth/presentation/decorators/roles.decorator';
import { Role } from '../../users/domain/value-objects/role.vo';
import { GetVehiclePositionsFeedUseCase } from '../application/use-cases/get-vehicle-positions-feed.use-case';
import { GetVehicleStateUseCase } from '../application/use-cases/get-vehicle-state.use-case';
import { ListVehicleStatesUseCase } from '../application/use-cases/list-vehicle-states.use-case';
import { ListVehicleStatesDto } from './dto/list-vehicle-states.dto';
import { VehicleStateResponseDto } from './dto/vehicle-state-response.dto';

@Controller('monitoring')
export class MonitoringController {
  constructor(
    private readonly listVehicleStates: ListVehicleStatesUseCase,
    private readonly getVehicleState: GetVehicleStateUseCase,
    private readonly getVehiclePositionsFeed: GetVehiclePositionsFeedUseCase,
  ) {}

  /** Estado operacional de la flota (personal de operacion). */
  @Roles(Role.Admin, Role.Reviewer)
  @Get('vehicles')
  async vehicles(@Query() query: ListVehicleStatesDto): Promise<VehicleStateResponseDto[]> {
    return (await this.listVehicleStates.execute(query)).map(VehicleStateResponseDto.from);
  }

  @Roles(Role.Admin, Role.Reviewer)
  @Get('vehicles/:vehicleKey')
  async vehicle(@Param('vehicleKey') vehicleKey: string): Promise<VehicleStateResponseDto> {
    return VehicleStateResponseDto.from(await this.getVehicleState.execute(vehicleKey));
  }

  /**
   * Feed GTFS-Realtime de posiciones (FULL_DATASET) para el motor de planificacion. Publico, como
   * los feeds GTFS-RT de las agencias: solo expone posicion, ruta y accesibilidad del vehiculo.
   */
  @Public()
  @Get('gtfs-rt/vehicle-positions')
  @Header('Content-Type', 'application/x-protobuf')
  @Header('Cache-Control', 'no-cache')
  async feed(): Promise<StreamableFile> {
    return new StreamableFile(Buffer.from(await this.getVehiclePositionsFeed.execute('protobuf')));
  }

  /** El mismo feed en JSON, para revisarlo sin herramientas de protobuf. */
  @Public()
  @Get('gtfs-rt/vehicle-positions.json')
  feedJson() {
    return this.getVehiclePositionsFeed.execute('json');
  }
}
