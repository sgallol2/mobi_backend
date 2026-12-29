import { INestApplication } from '@nestjs/common';
import { APP_FILTER } from '@nestjs/core';
import { Test } from '@nestjs/testing';
import request from 'supertest';
import { configureApp } from '../../../app.setup';
import { GEOCODER, Geocoder } from '../../../shared/application/ports/geocoder.port';
import { UnavailableError } from '../../../shared/domain/domain-error';
import { DomainErrorFilter } from '../../../shared/presentation/domain-error.filter';
import { FindPlaceAtPointUseCase } from '../application/use-cases/find-place-at-point.use-case';
import { PlanJourneyUseCase } from '../application/use-cases/plan-journey.use-case';
import { SearchPlacesUseCase } from '../application/use-cases/search-places.use-case';
import { JourneysController } from './journeys.controller';

const PLACE = { label: 'Parque de Aranjuez', context: 'Medellin', lat: 6.28, lon: -75.56 };

describe('JourneysController: lugares', () => {
  let app: INestApplication;
  const geocoder: jest.Mocked<Geocoder> = { search: jest.fn(), reverse: jest.fn() };
  const get = (url: string) => request(app.getHttpServer()).get(url);

  beforeAll(async () => {
    const moduleRef = await Test.createTestingModule({
      controllers: [JourneysController],
      providers: [
        SearchPlacesUseCase,
        FindPlaceAtPointUseCase,
        { provide: GEOCODER, useValue: geocoder },
        { provide: PlanJourneyUseCase, useValue: { execute: jest.fn() } },
        { provide: APP_FILTER, useClass: DomainErrorFilter },
      ],
    }).compile();
    app = moduleRef.createNestApplication();
    configureApp(app);
    await app.init();
  });
  afterAll(() => app.close());
  beforeEach(() => jest.resetAllMocks());

  it('busca con el texto recortado y el punto cercano', async () => {
    geocoder.search.mockResolvedValue([PLACE]);

    await get('/journeys/places/search?q=%20parque%20&lat=6.28&lon=-75.56').expect(200, { places: [PLACE] });

    expect(geocoder.search).toHaveBeenCalledWith('parque', { near: [6.28, -75.56], limit: 5 });
  });

  it.each([
    '/journeys/places/search',
    '/journeys/places/search?q=ab',
    '/journeys/places/search?q=parque&lat=6.28',
    '/journeys/places/reverse?lat=6.28',
    '/journeys/places/reverse?lat=95&lon=-75.56',
    '/journeys/places/reverse?lat=abc&lon=-75.56',
  ])('%s -> 400', async (url) => {
    await get(url).expect(400);
  });

  it('inversa sin resultado -> place null', async () => {
    geocoder.reverse.mockResolvedValue(null);
    await get('/journeys/places/reverse?lat=6.28&lon=-75.56').expect(200, { place: null });
  });

  it('proveedor caido -> 503', async () => {
    geocoder.reverse.mockRejectedValue(new UnavailableError('La geocodificacion no esta disponible'));
    await get('/journeys/places/reverse?lat=6.28&lon=-75.56').expect(503);
  });
});
