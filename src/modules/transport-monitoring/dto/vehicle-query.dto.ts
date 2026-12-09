import { IsIn, IsOptional, IsString, MaxLength } from 'class-validator';

export class VehicleQueryDto {
  @IsOptional()
  @IsString()
  @MaxLength(64)
  routeId?: string;

  @IsOptional()
  @IsIn(['MATCHED', 'ROUTE_ONLY', 'UNMATCHED'])
  matchStatus?: string;

  @IsOptional()
  @IsIn(['FRESH', 'STALE', 'OFFLINE'])
  freshness?: string;
}
