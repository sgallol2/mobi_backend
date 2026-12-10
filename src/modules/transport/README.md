# Transporte (`transport`)

Flota y quien la opera. Hoy es una frontera reservada: define el modelo (`Vehicle`) y el puerto
(`VehicleRepository`), sin adaptador, casos de uso ni endpoints.

| Responsabilidad | Estado |
|---|---|
| Catalogo de vehiculos (placa, accesibilidad) | Modelo y puerto definidos |
| Homologacion `vehicle_key` de la fuente -> `vehicle_id` | Pendiente: hoy `vehicle_state.vehicle_id` queda en null |
| Operadores, asignacion de buses a rutas | Fuera de alcance por ahora |

Endpoints previstos: `GET /transport/vehicles`, `GET /transport/vehicles/:vehicleId`,
`PUT /transport/vehicles/:vehicleId/source-mapping` (admin).

Integracion prevista: Monitoreo consultara la homologacion con un caso de uso exportado por este
modulo (p. ej. `ResolveVehicleUseCase`) a traves de un puerto propio, igual que hoy consulta a Red.
