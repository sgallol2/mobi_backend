import { Type } from 'class-transformer';
import {
  IsDefined,
  IsISO8601,
  IsLatitude,
  IsLongitude,
  IsNumber,
  IsOptional,
  Matches,
  ValidateNested,
} from 'class-validator';

export class PointDto {
  @IsNumber()
  @IsLatitude()
  lat!: number;

  @IsNumber()
  @IsLongitude()
  lon!: number;
}

export class PlanJourneyDto {
  @IsDefined()
  @ValidateNested()
  @Type(() => PointDto)
  origin!: PointDto;

  @IsDefined()
  @ValidateNested()
  @Type(() => PointDto)
  destination!: PointDto;

  /** ISO 8601 con zona (p. ej. 2027-01-13T07:30:00-05:00). Sin ella, ahora. */
  @IsOptional()
  @IsISO8601({ strict: true })
  @Matches(/T.*(Z|[+-]\d{2}:\d{2})$/, { message: 'departureTime debe incluir hora y zona' })
  departureTime?: string;
}
