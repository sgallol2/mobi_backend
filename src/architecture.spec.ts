import { existsSync, readdirSync, readFileSync, statSync } from 'fs';
import { dirname, join, relative, resolve, sep } from 'path';

/**
 * Reglas de la arquitectura hexagonal (ver docs/architecture.md):
 *   presentation ──▶ application ──▶ domain      infrastructure ──▶ application ──▶ domain
 * El dominio es TypeScript puro; la aplicacion no conoce frameworks de persistencia ni de HTTP;
 * un modulo no entra en la infraestructura ni en los puertos de otro.
 */
const SRC = __dirname;
const MODULES = join(SRC, 'modules');
const LAYERS = ['domain', 'application', 'infrastructure', 'presentation'];

const APPLICATION_FORBIDDEN_PACKAGES = [
  'typeorm', '@nestjs/typeorm', 'pg', 'jose', 'express', 'kafkajs', 'protobufjs',
  'class-validator', 'class-transformer', '@nestjs/config', '@nestjs/core',
];

function walk(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return walk(p);
    return p.endsWith('.ts') && !p.endsWith('.spec.ts') ? [p] : [];
  });
}

function importsOf(file: string): string[] {
  const src = readFileSync(file, 'utf8');
  return [...src.matchAll(/(?:from|import)\s+['"]([^'"]+)['"]/g)].map((m) => m[1]);
}

const toPosix = (p: string) => p.split(sep).join('/');
const inLayer = (target: string, layer: string) => new RegExp(`(^|/)${layer}(/|$)`).test(target);
/** Nombre del modulo de una ruta relativa a src (modules/<nombre>/...), o null. */
const moduleOf = (rel: string) => /^modules\/([^/]+)\//.exec(rel)?.[1] ?? null;

function check(files: string[], rule: (rel: string, spec: string, target: string | null) => string | null): string[] {
  return files.flatMap((file) =>
    importsOf(file).flatMap((spec) => {
      const target = spec.startsWith('.') ? toPosix(relative(SRC, resolve(dirname(file), spec))) : null;
      const problem = rule(toPosix(relative(SRC, file)), spec, target);
      return problem ? [problem] : [];
    }),
  );
}

const modules = readdirSync(MODULES).filter((m) => statSync(join(MODULES, m)).isDirectory());
const layerFiles = (layer: string) => modules.flatMap((m) => walk(join(MODULES, m, layer)));

describe('arquitectura hexagonal: regla de dependencias', () => {
  it('el dominio es puro: solo importa dominio (sin paquetes, sin aplicacion/infraestructura/presentacion)', () => {
    const files = [...layerFiles('domain'), ...walk(join(SRC, 'shared', 'domain'))];
    expect(files.length).toBeGreaterThan(0);
    const problems = check(files, (rel, spec, target) => {
      if (target === null) return `${rel}: importa el paquete '${spec}'`;
      if (['application', 'infrastructure', 'presentation'].some((l) => inLayer(target, l))) return `${rel}: importa '${spec}'`;
      return null;
    });
    expect(problems).toEqual([]);
  });

  it('la aplicacion no conoce persistencia, HTTP, mensajeria ni infraestructura', () => {
    const files = layerFiles('application');
    expect(files.length).toBeGreaterThan(0);
    const problems = check(files, (rel, spec, target) => {
      if (target === null) {
        return APPLICATION_FORBIDDEN_PACKAGES.some((p) => spec === p || spec.startsWith(`${p}/`))
          ? `${rel}: importa el paquete '${spec}'`
          : null;
      }
      return inLayer(target, 'infrastructure') || inLayer(target, 'presentation') ? `${rel}: importa '${spec}'` : null;
    });
    expect(problems).toEqual([]);
  });

  it('la presentacion no accede a la infraestructura (solo pasa por casos de uso)', () => {
    const files = [...layerFiles('presentation'), ...walk(join(SRC, 'shared', 'presentation'))];
    expect(files.length).toBeGreaterThan(0);
    const problems = check(files, (rel, spec, target) =>
      target !== null && inLayer(target, 'infrastructure') ? `${rel}: importa '${spec}'` : null,
    );
    expect(problems).toEqual([]);
  });

  it('un modulo no importa la infraestructura ni los puertos de otro modulo', () => {
    const files = modules.flatMap((m) => walk(join(MODULES, m)));
    const problems = check(files, (rel, spec, target) => {
      const from = moduleOf(rel);
      const to = target ? moduleOf(target) : null;
      if (!from || !to || from === to) return null;
      return inLayer(target!, 'infrastructure') || /\/application\/ports\//.test(target!)
        ? `${rel}: importa '${spec}' (interno de ${to})`
        : null;
    });
    expect(problems).toEqual([]);
  });
});

describe('arquitectura hexagonal: estructura de los modulos', () => {
  it.each(modules)('%s solo tiene capas, su <modulo>.module.ts y README.md en la raiz', (m) => {
    const extra = readdirSync(join(MODULES, m)).filter((name) => {
      const isDir = statSync(join(MODULES, m, name)).isDirectory();
      return isDir ? !LAYERS.includes(name) : name !== `${m}.module.ts` && name !== 'README.md';
    });
    expect(extra).toEqual([]);
  });

  it('los nombres de archivo siguen las convenciones de cada carpeta', () => {
    const rules: [RegExp, RegExp, string][] = [
      [/\/application\/use-cases\/[^/]+\.ts$/, /\.use-case\.ts$/, '<accion>-<entidad>.use-case.ts'],
      [/\/application\/ports\/[^/]+\.ts$/, /\.(repository|port)\.ts$/, '<entidad>.repository.ts o <concepto>.port.ts'],
      [/\/domain\/entities\/[^/]+\.ts$/, /\.entity\.ts$/, '<entidad>.entity.ts'],
      [/\/domain\/value-objects\/[^/]+\.ts$/, /\.vo\.ts$/, '<concepto>.vo.ts'],
      [/\/presentation\/dto\/[^/]+\.ts$/, /\.dto\.ts$/, '<accion>-<entidad>.dto.ts'],
    ];
    const files = [...modules.flatMap((m) => walk(join(MODULES, m))), ...walk(join(SRC, 'shared'))].map((f) =>
      toPosix(relative(SRC, f)),
    );
    const problems = files.flatMap((f) =>
      rules.filter(([where, name]) => where.test(f) && !name.test(f)).map(([, , expected]) => `${f}: se espera ${expected}`),
    );
    expect(problems).toEqual([]);
  });
});
