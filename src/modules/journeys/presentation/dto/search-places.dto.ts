import { Transform, Type } from 'class-transformer';
import { IsLatitude, IsLongitude, IsNumber, IsString, Length, ValidateIf } from 'class-validator';

export class SearchPlacesDto {
  @Transform(({ value }) => (typeof value === 'string' ? value.trim() : value))
  @IsString()
  @Length(3, 100)
  q!: string;

  /** Punto para priorizar lo cercano: lat y lon van juntos o no van. */
  @ValidateIf((dto: SearchPlacesDto) => dto.lat !== undefined || dto.lon !== undefined)
  @Type(() => Number)
  @IsNumber()
  @IsLatitude()
  lat?: number;

  @ValidateIf((dto: SearchPlacesDto) => dto.lat !== undefined || dto.lon !== undefined)
  @Type(() => Number)
  @IsNumber()
  @IsLongitude()
  lon?: number;
}
