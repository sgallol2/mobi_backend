import { Logger } from '@nestjs/common';
import { UnavailableError } from '../../../domain/domain-error';
import { PhotonGeocoder } from './photon-geocoder';

const feature = (properties: object, lon = -75.56, lat = 6.28) => ({
  geometry: { coordinates: [lon, lat] },
  properties,
});

describe('PhotonGeocoder', () => {
  const fetchMock = jest.spyOn(global, 'fetch');
  const answer = (features: object[], status = 200) =>
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ features }), { status }));
  const calledUrl = () => new URL(String(fetchMock.mock.calls[0][0]));
  const geocoder = new PhotonGeocoder('http://photon:2322/');

  beforeAll(() => jest.spyOn(Logger.prototype, 'warn').mockImplementation(() => undefined));
  beforeEach(() => fetchMock.mockReset());
  afterAll(() => jest.restoreAllMocks());

  it('busca dentro del Valle de Aburra, priorizando el punto dado', async () => {
    answer([feature({ name: 'Parque de Aranjuez', district: 'Aranjuez', city: 'Medellin' })]);

    await expect(geocoder.search('parque', { near: [6.28, -75.56], limit: 5 })).resolves.toEqual([
      { label: 'Parque de Aranjuez', context: 'Aranjuez, Medellin', lat: 6.28, lon: -75.56 },
    ]);
    expect(calledUrl().pathname).toBe('/api');
    expect(Object.fromEntries(calledUrl().searchParams)).toEqual({
      q: 'parque', limit: '5', bbox: '-75.80,5.98,-75.25,6.50', lat: '6.28', lon: '-75.56',
    });
  });

  it('sin nombre usa la via y el numero, y descarta lo que no tiene texto', async () => {
    answer([feature({}), feature({ street: 'Carrera 49', housenumber: '92-10', city: 'Medellin' })]);

    const places = await geocoder.search('carrera', { limit: 5 });

    expect(places).toEqual([{ label: 'Carrera 49 92-10', context: 'Medellin', lat: 6.28, lon: -75.56 }]);
  });

  it('no repite sugerencias con el mismo texto', async () => {
    answer([feature({ name: 'Parque' }), feature({ name: 'Parque' }, -75.57)]);

    await expect(geocoder.search('parque', { limit: 5 })).resolves.toHaveLength(1);
  });

  it('la inversa prefiere la direccion al nombre del sitio mas cercano', async () => {
    answer([
      feature({ type: 'other', name: 'Plazoleta' }),
      feature({ type: 'street', name: 'Carrera 50A', locality: 'Brasilia', district: 'Aranjuez', city: 'Medellin' }),
    ]);

    await expect(geocoder.reverse([6.28, -75.56])).resolves.toEqual({
      label: 'Carrera 50A', context: 'Brasilia, Aranjuez, Medellin', lat: 6.28, lon: -75.56,
    });
  });

  it('la inversa usa la via del sitio, y sin ninguna via cae a su nombre', async () => {
    answer([feature({ type: 'house', name: 'Banco', street: 'Carrera 49', city: 'Medellin' })]);
    await expect(geocoder.reverse([6.28, -75.56])).resolves.toMatchObject({ label: 'Carrera 49' });

    answer([feature({ type: 'other', name: 'Plazoleta', city: 'Medellin' })]);
    await expect(geocoder.reverse([6.28, -75.56])).resolves.toMatchObject({ label: 'Plazoleta' });
  });

  it('inversa sin resultados -> null', async () => {
    answer([]);
    await expect(geocoder.reverse([6.28, -75.56])).resolves.toBeNull();
    expect(calledUrl().pathname).toBe('/reverse');
  });

  it.each([
    ['responde con error', () => answer([], 500)],
    ['no responde', () => fetchMock.mockRejectedValue(new Error('timeout'))],
  ])('si Photon %s -> UnavailableError', async (_, arrange) => {
    arrange();
    await expect(geocoder.reverse([6.28, -75.56])).rejects.toBeInstanceOf(UnavailableError);
  });

  it('sin PHOTON_URL no llama a nadie', async () => {
    await expect(new PhotonGeocoder(undefined).reverse([6.28, -75.56])).rejects.toBeInstanceOf(UnavailableError);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
