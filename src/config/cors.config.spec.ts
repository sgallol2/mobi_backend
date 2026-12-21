import { parseCorsOrigins } from './cors.config';

describe('parseCorsOrigins', () => {
  it('separa por coma, recorta espacios y la barra final, e ignora vacios', () => {
    expect(parseCorsOrigins(' http://localhost:8082/ , https://admin.mobi.co ,')).toEqual([
      'http://localhost:8082',
      'https://admin.mobi.co',
    ]);
    expect(parseCorsOrigins(undefined)).toEqual([]);
  });
});
