# Backend NestJS (monolito). Imagen para el entorno local con Docker (ver README, "Entorno local con Docker").

FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM deps AS build
COPY tsconfig.json tsconfig.build.json nest-cli.json ./
COPY src ./src
RUN npm run build

FROM node:22-alpine AS runtime
ENV NODE_ENV=production
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force
COPY --from=build /app/dist ./dist
# Contratos publicados: el consumidor de Monitoreo los carga en tiempo de ejecucion.
COPY libs/contracts/proto ./libs/contracts/proto
USER node
EXPOSE 3000
CMD ["node", "dist/main"]
