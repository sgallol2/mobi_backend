# Conclusion de la PoC del motor de rutas (2026-12-23)

**OTP sirve para el piloto de MOBI.** Responde a tiempo, trata la accesibilidad desconocida sin ocultarla y cabe en el
presupuesto. Lo que limita la cobertura son los datos de buses y de accesibilidad, no el motor.

Las decisiones de abajo son una propuesta: falta que el equipo las apruebe.

## Decisiones propuestas

| Tema | Decision | Por que |
|---|---|---|
| **Motor** | OTP 2.8.1, una instancia en EC2: `t3.medium` en desarrollo y `c7a.large` en el piloto | Con 10 min de ventana, el 95 % de las consultas en silla tarda hasta 1,5 s en la `c7a.large` (meta: 3 s). Unos USD 36 y 80 al mes. MOTIS no usa la pendiente a pie, asi que no aporta nada que falte |
| **Accesibilidad desconocida** | Ofrecer la ruta con aviso visible de "accesibilidad sin confirmar". El backend descarta lo que se sabe no accesible | Si OTP excluye lo desconocido, una persona en silla no recibe ninguna ruta (0 de 26). OTP penaliza lo no accesible, pero puede ofrecerlo si no hay otra opcion |
| **Pendiente maxima** | La filtra el backend con el limite de cada persona, como aviso y no como garantia | OTP solo admite un limite por servidor. Los dos modelos de elevacion comparados discrepan en 13 % de las calles sobre si superan 8,3 % |
| **Google** | No integrar Routes en el piloto, ni como respaldo ni para trafico | Cubre 26 de 26 viajes, pero no dice si son accesibles y sus terminos prohiben pasarlos a voz sintetizada, mostrarlos junto a un mapa OSM y guardarlos. Su trafico es para carro |

Cuando no haya ruta, la app lo dice con claridad. Abrir Google Maps desde un boton es una alternativa por evaluar: no se probo.

## Que tan bien responde

26 viajes de la zona piloto, con el grafo vigente (`piloto-867723183405`):

| | Con ruta | Observacion |
|---|---|---|
| Sin silla | **19 de 26** | Incluye 5 que aparecen al buscar salidas hasta 60 min despues. 12 correctas, 7 dudosas, 0 incorrectas |
| En silla | **14 de 26**; 16 si la persona pide buscar mas tarde | No significa accesible confirmado: el Metro marca todas sus paradas como accesibles |

- Los 7 sin ruta necesitan buses que no tenemos, sobre todo hacia el sur y Bello.
- Con horarios legales en 13 rutas mas y velocidades por calle en 3 (2026-12-28) la cobertura no cambia
  ([corrida](resultados/viajes-piloto-piloto-ventana10-reintento60-actos-y-telemetria.md)). Los veredictos son del grafo anterior; cambian
  la ruta o el tiempo en V05, V18, V19 y V23.
- La revision de las rutas se hizo con mapas y horarios, no con personas de la zona ([detalle](resultados/revision-viajes.md)).

## Que falta construir en el backend

1. Adaptador de OTP en `journeys` ([guia y contrato](../../infra/otp/README.md)).
2. Filtros despues de OTP: no accesible, pendiente y caminata maxima. **Sin ellos no debe usarse con personas en silla.**
3. Segundo intento de 60 min: automatico sin silla; en silla, solo si la persona lo pide.
4. Si se cierra una parada, volver a consultar sin las rutas que la usan. OTP no puede excluir paradas; en la
   simulacion resolvio 91 % de los casos en silla ([detalle](resultados/via-exclusion.md)).
5. Mostrar siempre la hora de salida y si el horario es supuesto.

## Riesgos que siguen abiertos

| Riesgo | Como se reduce |
|---|---|
| En los buses, horario legal y no observado en 27 rutas y supuesto en 2; velocidad supuesta en 26; recorridos anteriores al cambio de julio de 2026 en 006, 022, 023, 024, 041 y 042; integradas del Metro con datos de 2024; linea A ajustada con fuentes no oficiales | Reemplazarlos por lo que mida la telemetria y por el GTFS que publique el Metro ([datos faltantes](../../ingestion/data/datos-faltantes.md)) |
| Casi no hay datos de accesibilidad: en OSM, aceras 29 % y rebajes de anden 2 % | Levantamiento propio, empezando por paradas y transbordos del piloto |
| Pendientes sin comprobar en la calle | Medir una muestra donde los dos modelos discrepan |
| Nadie de la zona ha confirmado las rutas | 5 preguntas del informe y 3 a 5 viajes en persona |
| Tiempos de AWS medidos con el grafo anterior | Repetir en el proximo despliegue |

**Volver a evaluar el motor** si se necesitan cuatro o mas consultas en silla a la vez, si al sumar buses la consulta en
silla pasa de 3 s, o al actualizar OTP (la 2.10 anuncia mejoras de rendimiento; no se probo).
