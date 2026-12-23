/** Lugar devuelto por el geocodificador: un nombre para mostrar y su coordenada WGS84. */
export interface Place {
  /** Texto principal: nombre del sitio o via. */
  label: string;
  /** Texto secundario para distinguir homonimos (via, barrio, municipio). Puede ir vacio. */
  context: string;
  lat: number;
  lon: number;
}
