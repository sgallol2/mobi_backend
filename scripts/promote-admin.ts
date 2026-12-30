/**
 * Asigna el rol admin a un usuario por su cognito sub (primer administrador).
 * Crea el perfil si todavia no existe. Uso:
 *   npm run admin:promote -- <cognito-sub>
 * Lee DATABASE_URL del entorno o de .env.
 */
import 'dotenv/config';
import { DataSource } from 'typeorm';

async function main() {
  const sub = process.argv[2];
  if (!sub) {
    console.error('Uso: npm run admin:promote -- <cognito-sub>');
    process.exit(1);
  }
  if (!process.env.DATABASE_URL) {
    console.error('Falta DATABASE_URL');
    process.exit(1);
  }

  const ds = new DataSource({ type: 'postgres', url: process.env.DATABASE_URL });
  await ds.initialize();
  try {
    const rows = await ds.transaction(async (m) => {
      await m.query(
        'INSERT INTO users.user_profile (cognito_sub) VALUES ($1) ON CONFLICT (cognito_sub) DO NOTHING',
        [sub],
      );
      // role_updated_by queda en NULL: lo asigno el script, no una persona.
      await m.query(
        `UPDATE users.user_profile
            SET role = 'admin', role_updated_at = now(), role_updated_by = NULL, updated_at = now()
          WHERE cognito_sub = $1`,
        [sub],
      );
      // Se relee aparte: el formato de retorno de UPDATE ... RETURNING varia entre versiones del driver.
      return m.query('SELECT user_id, role FROM users.user_profile WHERE cognito_sub = $1', [sub]);
    });
    console.log(`OK: usuario ${rows[0].user_id} ahora es ${rows[0].role}`);
  } finally {
    await ds.destroy();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
