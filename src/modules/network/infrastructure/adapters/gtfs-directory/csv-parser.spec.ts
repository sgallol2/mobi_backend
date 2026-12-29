import { mkdtempSync, rmSync, writeFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import { parseCsv, readCsvColumns } from './csv-parser';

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

describe('readCsvColumns', () => {
  const dir = mkdtempSync(join(tmpdir(), 'csv-'));
  afterAll(() => rmSync(dir, { recursive: true, force: true }));

  it('lee igual aunque el trozo corte comillas, CRLF o un caracter de varios bytes', () => {
    const text = '\ufefftrip_id,nota,stop_id\r\n1,"Cra ""45"", Nariño\r\nnorte",P1\r\n\r\n2,,P2';
    const path = join(dir, 'stop_times.txt');
    writeFileSync(path, text);
    const expected = parseCsv(text).map(({ trip_id, nota, stop_id }) => ({ trip_id, nota, stop_id }));
    for (const size of [1, 2, 3, 7, 1024]) {
      expect([...readCsvColumns(path, ['trip_id', 'nota', 'stop_id'], size)]).toEqual(expected);
    }
  });
});
