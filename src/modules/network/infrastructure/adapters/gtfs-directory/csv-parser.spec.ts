import { parseCsv } from './csv-parser';

describe('parseCsv (GTFS)', () => {
  it('lee encabezado, BOM, CRLF y espacios alrededor de los campos', () => {
    expect(parseCsv('﻿route_id, route_short_name\r\n90210 ,041\r\n')).toEqual([
      { route_id: '90210', route_short_name: '041' },
    ]);
  });

  it('respeta comillas, comas y saltos de linea dentro de un campo', () => {
    expect(parseCsv('stop_id,stop_name\n1,"Calle 1, ""Aranjuez""\nNorte"')).toEqual([
      { stop_id: '1', stop_name: 'Calle 1, "Aranjuez"\nNorte' },
    ]);
  });

  it('ignora lineas vacias y devuelve [] sin encabezado', () => {
    expect(parseCsv('a,b\n\n1,2\n\n')).toEqual([{ a: '1', b: '2' }]);
    expect(parseCsv('')).toEqual([]);
  });
});
