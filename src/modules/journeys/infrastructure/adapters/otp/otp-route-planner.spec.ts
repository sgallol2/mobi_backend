import { UnavailableError, UnprocessableError } from '../../../../../shared/domain/domain-error';
import { OtpRoutePlanner } from './otp-route-planner';

const REQUEST = {
  origin: [6.3, -75.55] as const,
  destination: [6.25, -75.56] as const,
  departure: new Date('2027-01-13T12:30:00Z'),
  wheelchair: true,
};
const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
const empty = (code?: string) => ({
  data: { planConnection: { routingErrors: code ? [{ code }] : [], edges: [] } },
});

describe('OtpRoutePlanner', () => {
  const fetchMock = jest.spyOn(global, 'fetch');
  beforeEach(() => fetchMock.mockReset());
  afterAll(() => fetchMock.mockRestore());

  it('en silla envia la preferencia y la ventana de 10 minutos', async () => {
    fetchMock.mockResolvedValue(answer(empty()));

    await expect(new OtpRoutePlanner('http://otp', 1).plan(REQUEST)).resolves.toEqual([]);

    const { variables } = JSON.parse(fetchMock.mock.calls[0][1]!.body as string);
    expect(variables.window).toBe('PT10M');
    expect(variables.preferences).toEqual({ accessibility: { wheelchair: { enabled: true } } });
  });

  it('errores con HTTP 200 -> no disponible', async () => {
    fetchMock.mockResolvedValue(answer({ errors: [{ message: 'TIMEOUT!' }] }));
    await expect(new OtpRoutePlanner('http://otp', 1).plan(REQUEST)).rejects.toThrow(UnavailableError);
  });

  it('fuera del mapa -> 422', async () => {
    fetchMock.mockResolvedValue(answer(empty('OUTSIDE_BOUNDS')));
    await expect(new OtpRoutePlanner('http://otp', 1).plan(REQUEST)).rejects.toThrow(UnprocessableError);
  });

  it('rechaza por encima del tope y libera el cupo al terminar', async () => {
    fetchMock.mockImplementation(async () => answer(empty()));
    const planner = new OtpRoutePlanner('http://otp', 1);

    const first = planner.plan(REQUEST);
    await expect(planner.plan(REQUEST)).rejects.toThrow('ocupado');
    await first;
    await expect(planner.plan(REQUEST)).resolves.toEqual([]);
  });
});
