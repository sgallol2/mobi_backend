import 'dotenv/config';
import { DataSource } from 'typeorm';

/** DataSource para el CLI de migraciones (npm run migration:run). */
export default new DataSource({
  type: 'postgres',
  url: process.env.DATABASE_URL,
  migrations: [__dirname + '/migrations/*.{ts,js}'],
});
