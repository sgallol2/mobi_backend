import { INestApplication } from '@nestjs/common';
import { Test } from '@nestjs/testing';
import request from 'supertest';
import { DataSource } from 'typeorm';
import { AppModule } from '../src/app.module';
import { configureApp } from '../src/app.setup';
import { InitUsers1765200000000 } from '../src/database/migrations/1765200000000-InitUsers';
import { InitTransportMonitoring1765300000000 } from '../src/database/migrations/1765300000000-InitTransportMonitoring';
import { ModuleSchemas1765900000000 } from '../src/database/migrations/1765900000000-ModuleSchemas';
import { UserRegistration1765400000000 } from '../src/database/migrations/1765400000000-UserRegistration';
import { InitJourneys1765700000000 } from '../src/database/migrations/1765700000000-InitJourneys';
import { JWKS_PROVIDER } from '../src/modules/auth/infrastructure/adapters/cognito/jwks.provider';
import { SignOptions, TestKeys, createTestKeys, signToken } from './helpers/tokens';

/**
 * Pruebas de integracion: requieren Postgres (docker compose up -d).
 * Usan la base user_incidents_test (TEST_DATABASE_URL para cambiarla) y la
 * DESTRUYEN y recrean al empezar.
 */
describe('MOBI backend (e2e)', () => {
  let app: INestApplication;
  let ds: DataSource;
  let keys: TestKeys;

  const api = () => request(app.getHttpServer());
  const bearer = async (sub: string, o: Partial<SignOptions> = {}) =>
    `Bearer ${await signToken(keys.privateKey, { sub, ...o })}`;
  const count = async (table: string): Promise<number> =>
    (await ds.query(`SELECT count(*)::int AS n FROM ${table}`))[0].n;

  async function me(sub: string) {
    const res = await api().get('/me').set('Authorization', await bearer(sub));
    expect(res.status).toBe(200);
    return res.body as { userId: string; role: string };
  }
  const LEGAL = { acceptedTermsVersion: 1, acceptedDataPolicyVersion: 1 };
  /** Completa el registro de una persona ciudadana (terminos y politica de datos). */
  async function register(sub: string) {
    await api().post('/me/registration').set('Authorization', await bearer(sub)).send(LEGAL).expect(200);
  }
  async function withRole(sub: string, role: string): Promise<string> {
    const { userId } = await me(sub);
    await ds.query('UPDATE users.user_profile SET role = $2 WHERE user_id = $1', [userId, role]);
    return userId;
  }

  beforeAll(async () => {
    const mig = new DataSource({
      type: 'postgres',
      url: process.env.DATABASE_URL,
      // Viajes: la expiracion consulta sus tablas al arrancar la aplicacion.
      migrations: [
        InitUsers1765200000000,
        InitTransportMonitoring1765300000000,
        UserRegistration1765400000000,
        InitJourneys1765700000000,
        ModuleSchemas1765900000000,
      ],
    });
    await mig.initialize();
    // dropDatabase() no borra los esquemas de los modulos (no hay entidades en este DataSource).
    await mig.query('DROP SCHEMA IF EXISTS users, journeys, monitoring, transport_monitoring, public CASCADE');
    await mig.query('CREATE SCHEMA public');
    await mig.runMigrations();
    await mig.destroy();

    keys = await createTestKeys();
    const moduleRef = await Test.createTestingModule({ imports: [AppModule] })
      .overrideProvider(JWKS_PROVIDER)
      .useValue(keys.jwks)
      .compile();
    app = moduleRef.createNestApplication();
    configureApp(app);
    await app.init();
    ds = app.get(DataSource);
  });

  afterAll(async () => {
    await app?.close();
  });

  beforeEach(async () => {
    await ds.query('TRUNCATE users.legal_acceptance, users.consent_record, users.accessibility_profile, users.user_profile CASCADE');
  });

  describe('autenticacion', () => {
    it('/health es publico', async () => {
      await api().get('/health').expect(200, { status: 'ok' });
    });

    it('sin token -> 401', async () => {
      await api().get('/me').expect(401);
    });

    it('token vencido -> 401', async () => {
      const exp = Math.floor(Date.now() / 1000) - 60;
      await api().get('/me').set('Authorization', await bearer('s1', { exp })).expect(401);
    });

    it('ID token en lugar de access token -> 401', async () => {
      await api().get('/me').set('Authorization', await bearer('s1', { tokenUse: 'id' })).expect(401);
    });

    it('client_id distinto -> 401', async () => {
      await api().get('/me').set('Authorization', await bearer('s1', { clientId: 'otro' })).expect(401);
    });

    it('el rol NO se toma del token: grupos o claims de rol no elevan privilegios', async () => {
      const extraClaims = { 'cognito:groups': ['admin'], 'custom:role': 'admin', role: 'admin' };
      const auth = await bearer('s1', { extraClaims });
      const res = await api().get('/me').set('Authorization', auth).expect(200);
      expect(res.body.role).toBe('citizen');
      await api()
        .patch(`/users/${res.body.userId}/role`)
        .set('Authorization', auth)
        .send({ role: 'admin' })
        .expect(403);
    });
  });

  describe('aprovisionamiento perezoso', () => {
    it('la primera peticion crea el perfil como citizen y las siguientes lo reutilizan', async () => {
      const first = await me('sub-new');
      expect(first.role).toBe('citizen');
      const second = await me('sub-new');
      expect(second.userId).toBe(first.userId);
      expect(await count('users.user_profile')).toBe(1);
    });

    it('peticiones simultaneas con el mismo sub nuevo crean una sola fila', async () => {
      const auth = await bearer('sub-race');
      const results = await Promise.all(
        Array.from({ length: 10 }, () => api().get('/me').set('Authorization', auth)),
      );
      expect(results.every((r) => r.status === 200)).toBe(true);
      expect(new Set(results.map((r) => r.body.userId)).size).toBe(1);
      expect(await count('users.user_profile')).toBe(1);
    });
  });

  describe('/me', () => {
    it('permite cambiar el idioma y valida el valor', async () => {
      const auth = await bearer('s1');
      await api().patch('/me').set('Authorization', auth).send({ language: 'en' }).expect(200);
      expect((await api().get('/me').set('Authorization', auth)).body.language).toBe('en');
      await api().patch('/me').set('Authorization', auth).send({ language: 'xx' }).expect(400);
    });

    it('rechaza intentos de escribir el rol por /me', async () => {
      const auth = await bearer('s1');
      await api().patch('/me').set('Authorization', auth).send({ role: 'admin' }).expect(400);
      expect((await api().get('/me').set('Authorization', auth)).body.role).toBe('citizen');
    });
  });

  describe('cambio de rol', () => {
    it('un citizen no puede cambiar roles (403)', async () => {
      await register('citizen-1');
      const { userId } = await me('citizen-1');
      await api()
        .patch(`/users/${userId}/role`)
        .set('Authorization', await bearer('citizen-1'))
        .send({ role: 'admin' })
        .expect(403);
    });

    it('un admin cambia el rol y queda rastro de quien y cuando', async () => {
      const adminId = await withRole('admin-1', 'admin');
      const { userId } = await me('target');
      const res = await api()
        .patch(`/users/${userId}/role`)
        .set('Authorization', await bearer('admin-1'))
        .send({ role: 'reviewer' })
        .expect(200);
      expect(res.body.role).toBe('reviewer');
      const [row] = await ds.query(
        'SELECT role_updated_by, role_updated_at FROM users.user_profile WHERE user_id = $1',
        [userId],
      );
      expect(row.role_updated_by).toBe(adminId);
      expect(row.role_updated_at).not.toBeNull();
    });

    it('valida id y rol', async () => {
      await withRole('admin-1', 'admin');
      const auth = await bearer('admin-1');
      await api().patch('/users/no-es-uuid/role').set('Authorization', auth).send({ role: 'admin' }).expect(400);
      const { userId } = await me('t');
      await api().patch(`/users/${userId}/role`).set('Authorization', auth).send({ role: 'superuser' }).expect(400);
      await api()
        .patch('/users/00000000-0000-4000-8000-000000000000/role')
        .set('Authorization', auth)
        .send({ role: 'citizen' })
        .expect(404);
    });

    it('no se puede quitar el rol al ultimo admin', async () => {
      const adminId = await withRole('admin-1', 'admin');
      await api()
        .patch(`/users/${adminId}/role`)
        .set('Authorization', await bearer('admin-1'))
        .send({ role: 'citizen' })
        .expect(409);
    });

    it('con dos admins se puede degradar a uno, pero no al que queda', async () => {
      const a = await withRole('admin-a', 'admin');
      const b = await withRole('admin-b', 'admin');
      await api().patch(`/users/${b}/role`).set('Authorization', await bearer('admin-a')).send({ role: 'citizen' }).expect(200);
      await api().patch(`/users/${a}/role`).set('Authorization', await bearer('admin-a')).send({ role: 'citizen' }).expect(409);
    });

    it('dos admins que se degradan a la vez no dejan el sistema sin admins', async () => {
      const a = await withRole('admin-a', 'admin');
      const b = await withRole('admin-b', 'admin');
      const [r1, r2] = await Promise.all([
        api().patch(`/users/${b}/role`).set('Authorization', await bearer('admin-a')).send({ role: 'citizen' }),
        api().patch(`/users/${a}/role`).set('Authorization', await bearer('admin-b')).send({ role: 'citizen' }),
      ]);
      expect([r1.status, r2.status].filter((s) => s === 200)).toHaveLength(1);
      const [{ n }] = await ds.query("SELECT count(*)::int AS n FROM users.user_profile WHERE role = 'admin'");
      expect(n).toBe(1);
    });
  });

  describe('perfil de accesibilidad y consentimiento', () => {
    const profile = {
      mobilityMode: 'wheelchair',
      stepFreeRequired: true,
      maxSlopePct: 6,
      maxWalkM: 300,
      transferTimeFactor: 1.5,
      audioGuidance: false,
      highContrast: true,
    };
    const put = async (sub: string, body: object) =>
      api().put('/me/accessibility-profile').set('Authorization', await bearer(sub)).send(body);

    // El perfil es para personas ya registradas (ver describe 'registro').
    beforeEach(async () => {
      await register('c1');
      await register('c2');
    });

    it('sin perfil declarado, GET responde 404', async () => {
      await api().get('/me/accessibility-profile').set('Authorization', await bearer('c1')).expect(404);
    });

    it('sin aceptar la politica no se crea perfil ni consentimiento (422)', async () => {
      const res = await put('c1', profile);
      expect(res.status).toBe(422);
      expect(res.body.code).toBe('CONSENT_REQUIRED');
      expect(res.body.currentPolicyVersion).toBe(1);
      expect(await count('users.accessibility_profile')).toBe(0);
      expect(await count('users.consent_record')).toBe(0);
    });

    it('con una version de politica distinta tampoco (422)', async () => {
      expect((await put('c1', { ...profile, acceptedPolicyVersion: 99 })).status).toBe(422);
      expect(await count('users.consent_record')).toBe(0);
    });

    it('aceptando la politica crea consentimiento y perfil juntos', async () => {
      const res = await put('c1', { ...profile, acceptedPolicyVersion: 1 });
      expect(res.status).toBe(200);
      const [consent] = await ds.query('SELECT purpose, policy_version, revoked_at FROM users.consent_record');
      expect(consent).toMatchObject({ purpose: 'accessibility_profile', policy_version: 1, revoked_at: null });
      const got = await api().get('/me/accessibility-profile').set('Authorization', await bearer('c1')).expect(200);
      expect(got.body).toMatchObject(profile);
    });

    it('actualizar el perfil existente no vuelve a pedir ni duplica el consentimiento', async () => {
      await put('c1', { ...profile, acceptedPolicyVersion: 1 });
      const res = await put('c1', { mobilityMode: 'walking' });
      expect(res.status).toBe(200);
      expect(res.body).toMatchObject({ mobilityMode: 'walking', stepFreeRequired: false, maxSlopePct: null, transferTimeFactor: 1 });
      expect(await count('users.consent_record')).toBe(1);
    });

    it('valida los campos', async () => {
      const base = { ...profile, acceptedPolicyVersion: 1 };
      expect((await put('c1', { ...base, mobilityMode: 'volando' })).status).toBe(400);
      expect((await put('c1', { ...base, maxSlopePct: 99 })).status).toBe(400);
      expect((await put('c1', { ...base, transferTimeFactor: 0.5 })).status).toBe(400);
      expect((await put('c1', { ...base, campoExtra: true })).status).toBe(400);
      expect(await count('users.accessibility_profile')).toBe(0);
    });

    it('revocar borra el perfil, conserva el consentimiento con revoked_at y es idempotente', async () => {
      await put('c1', { ...profile, acceptedPolicyVersion: 1 });
      const auth = await bearer('c1');
      await api().delete('/me/accessibility-profile').set('Authorization', auth).expect(204);
      await api().get('/me/accessibility-profile').set('Authorization', auth).expect(404);
      expect(await count('users.accessibility_profile')).toBe(0);
      const [consent] = await ds.query('SELECT revoked_at FROM users.consent_record');
      expect(consent.revoked_at).not.toBeNull();
      await api().delete('/me/accessibility-profile').set('Authorization', auth).expect(204);
    });

    it('tras revocar hay que consentir de nuevo y se conserva el historial', async () => {
      await put('c1', { ...profile, acceptedPolicyVersion: 1 });
      await api().delete('/me/accessibility-profile').set('Authorization', await bearer('c1')).expect(204);
      expect((await put('c1', profile)).status).toBe(422);
      expect((await put('c1', { ...profile, acceptedPolicyVersion: 1 })).status).toBe(200);
      const list = await api().get('/me/consents').set('Authorization', await bearer('c1')).expect(200);
      expect(list.body).toHaveLength(2);
      expect(list.body.filter((c: any) => c.revokedAt === null)).toHaveLength(1);
    });

    it('reviewer y admin no pueden tener perfil de accesibilidad (403)', async () => {
      await withRole('rev', 'reviewer');
      await withRole('adm', 'admin');
      expect((await put('rev', { ...profile, acceptedPolicyVersion: 1 })).status).toBe(403);
      expect((await put('adm', { ...profile, acceptedPolicyVersion: 1 })).status).toBe(403);
      expect(await count('users.consent_record')).toBe(0);
    });

    it('creaciones simultaneas dejan un solo consentimiento vigente', async () => {
      const results = await Promise.all(
        Array.from({ length: 5 }, () => put('c1', { ...profile, acceptedPolicyVersion: 1 })),
      );
      expect(results.every((r) => r.status === 200)).toBe(true);
      expect(await count('users.consent_record')).toBe(1);
      expect(await count('users.accessibility_profile')).toBe(1);
    });

    it('cada persona solo ve su propio perfil', async () => {
      await put('c1', { ...profile, acceptedPolicyVersion: 1 });
      await api().get('/me/accessibility-profile').set('Authorization', await bearer('c2')).expect(404);
    });
  });

  describe('registro', () => {
    const post = async (sub: string, body: object) =>
      api().post('/me/registration').set('Authorization', await bearer(sub)).send(body);

    it('las versiones vigentes de los documentos son publicas', async () => {
      await api()
        .get('/legal/documents')
        .expect(200, { termsOfService: { version: 1 }, personalDataPolicy: { version: 1 } });
      await api().get('/accessibility/policy').expect(200, { version: 1 });
    });

    it('sin registro, el citizen puede ver /me pero nada mas (403 REGISTRATION_INCOMPLETE)', async () => {
      const auth = await bearer('nuevo');
      const res = await api().get('/me').set('Authorization', auth).expect(200);
      expect(res.body.registeredAt).toBeNull();
      await api().patch('/me').set('Authorization', auth).send({ language: 'en' }).expect(200);
      for (const path of ['/me/accessibility-profile', '/me/consents']) {
        const r = await api().get(path).set('Authorization', auth);
        expect(r.status).toBe(403);
        expect(r.body.code).toBe('REGISTRATION_INCOMPLETE');
      }
    });

    it('aceptando las versiones vigentes queda registrado y con rastro de cada aceptacion', async () => {
      const res = await post('c1', LEGAL);
      expect(res.status).toBe(200);
      expect(res.body.registeredAt).not.toBeNull();
      const rows = await ds.query('SELECT document, version FROM users.legal_acceptance ORDER BY document');
      expect(rows).toEqual([
        { document: 'personal_data_policy', version: 1 },
        { document: 'terms_of_service', version: 1 },
      ]);
      await api().get('/me/accessibility-profile').set('Authorization', await bearer('c1')).expect(404);
    });

    it('con una version que no es la vigente responde 422 y no registra nada', async () => {
      const res = await post('c1', { ...LEGAL, acceptedTermsVersion: 7 });
      expect(res.status).toBe(422);
      expect(res.body).toMatchObject({
        code: 'LEGAL_VERSION_MISMATCH',
        currentVersions: { termsOfService: 1, personalDataPolicy: 1 },
      });
      expect(await count('users.legal_acceptance')).toBe(0);
      expect((await me('c1') as any).registeredAt).toBeNull();
    });

    it('valida el cuerpo', async () => {
      expect((await post('c1', {})).status).toBe(400);
      expect((await post('c1', { ...LEGAL, acceptedTermsVersion: 0 })).status).toBe(400);
      expect((await post('c1', { ...LEGAL, extra: true })).status).toBe(400);
    });

    it('es idempotente, tambien con peticiones simultaneas', async () => {
      const results = await Promise.all(Array.from({ length: 5 }, () => post('c1', LEGAL)));
      expect(results.every((r) => r.status === 200)).toBe(true);
      expect(new Set(results.map((r) => r.body.registeredAt)).size).toBe(1);
      expect(await count('users.legal_acceptance')).toBe(2);
    });

    it('el personal no pasa por el registro ciudadano', async () => {
      await withRole('rev', 'reviewer');
      await api().get('/me/consents').set('Authorization', await bearer('rev')).expect(200);
      expect((await post('rev', LEGAL)).status).toBe(403);
    });
  });
});
