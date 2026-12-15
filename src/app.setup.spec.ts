import { Controller, Get, INestApplication } from '@nestjs/common';
import { Test } from '@nestjs/testing';
import request from 'supertest';
import { configureApp } from './app.setup';
import { AppRole } from './config/app-role';

@Controller()
class FakeController {
  @Get('health')
  health() {
    return { status: 'ok' };
  }

  @Get('me')
  me() {
    return { userId: 'u1' };
  }
}

describe('configureApp segun APP_ROLE', () => {
  let app: INestApplication;

  async function start(role: AppRole) {
    const moduleRef = await Test.createTestingModule({ controllers: [FakeController] }).compile();
    app = moduleRef.createNestApplication();
    configureApp(app, role);
    await app.init();
  }

  afterEach(async () => {
    await app?.close();
  });

  it.each<AppRole>(['all', 'api'])('%s atiende todas las rutas', async (role) => {
    await start(role);
    await request(app.getHttpServer()).get('/health').expect(200);
    await request(app.getHttpServer()).get('/me').expect(200, { userId: 'u1' });
  });

  it('worker solo responde /health', async () => {
    await start('worker');
    await request(app.getHttpServer()).get('/health').expect(200, { status: 'ok' });
    const res = await request(app.getHttpServer()).get('/me').expect(404);
    expect(res.body.message).toBe('APP_ROLE=worker solo expone /health');
  });
});
