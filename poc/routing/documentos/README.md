# Grupo 4: revision de documentos (T13, T11 y T4)

Consultado el 2026-12-22 en las fuentes oficiales enlazadas. Es una lectura propia, no asesoria legal.

## Conclusion

| Prueba | Resultado | Decision que apoya |
|---|---|---|
| T13 | OTP y MOTIS estan activos; no hay senales de abandono | Seguir con OTP |
| T4 | MOTIS lee `frequencies.txt` y su flujo es simple, pero **no usa la pendiente al caminar ni en silla** | No montar MOTIS: no resuelve la unica razon para cambiar |
| T11 | Google es asequible, pero sus terminos limitan voz, mapa y almacenamiento | Google solo como respaldo, en una pantalla sin mapa OSM y sin voz propia |

## T13. Actividad de OTP y MOTIS

Ultimos 12 meses, segun la API de GitHub.

| | [OTP](https://github.com/opentripplanner/OpenTripPlanner) | [MOTIS](https://github.com/motis-project/motis) |
|---|---|---|
| Ultima version | 2.10.0 (2026-09-09), una cada 6 meses | 2.11.4 (2026-10-21), casi una al mes |
| PR integrados | 834 | 274 |
| Issues abiertos / cerrados en el ano | 224 / 218 | 193 / 143 |
| Cuentas con commits (con bots) | 45 | 42 |
| Commits de las 3 cuentas mas activas | 55 % | 68 % |
| Licencia | LGPL 3 | MIT |

- Usamos OTP 2.8.1, dos versiones atras. La 2.9 pasa a Java 25; la 2.10 anuncia mejoras de rendimiento
  y conserva la pendiente real en tramos de mas de 35 %.
- La 2.11, sin publicar, da a la silla su propia velocidad
  ([#8146](https://github.com/opentripplanner/OpenTripPlanner/pull/8146)) y acelera la busqueda de
  alternativas cerca de 10 % ([#8304](https://github.com/opentripplanner/OpenTripPlanner/pull/8304)).
  Esa mejora sola no resuelve los 39 s de la consulta en silla.
- Conviene probar la 2.10 antes de T5, para no medir en AWS una version que se va a cambiar.

## T4. MOTIS (leido, no ejecutado)

| Punto | Hallazgo | Fuente |
|---|---|---|
| Frecuencias | Lee `frequencies.txt`, con `exact_times` 0 y 1 | [nigiri, `trip.cc`](https://github.com/motis-project/nigiri/blob/master/src/loader/gtfs/trip.cc) |
| Flujo | `motis config`, `motis import`, `motis server`; hay binario para Windows | [README](https://github.com/motis-project/motis/blob/v2.11.4/README.md) |
| Silla | Perfil `WHEELCHAIR` por solicitud. `wheelchair_accessible` solo cuenta si vale 1: desconocido es igual a no accesible | [openapi](https://github.com/motis-project/motis/blob/v2.11.4/openapi.yaml), `trip.cc` |
| Pendiente | `elevationCosts` solo se aplica a `BIKE`, con niveles y sin maximo en grados | [openapi](https://github.com/motis-project/motis/blob/v2.11.4/openapi.yaml) |

`docs/motor-rutas-gtfs.md` nombra a MOTIS como opcion para la pendiente maxima personal: con la version
2.11.4 no lo es. Quedan el post-proceso o una instancia de OTP por rango.

## T11. Google Routes

### Precio

[Lista](https://developers.google.com/maps/billing-and-pricing/pricing) y
[SKU](https://developers.google.com/maps/billing-and-pricing/sku-details/routes), precio global por 1.000.

| Uso | SKU | Gratis al mes | Precio |
|---|---|---|---|
| Ruta en transporte publico | Essentials (inferido) | 10.000 | USD 5 |
| Ruta con trafico | Pro | 5.000 | USD 10 |
| Trafico sobre la linea del recorrido | Enterprise | 1.000 | USD 15 |

Google no nombra el transporte publico en sus SKU; se infiere Essentials porque no aparece entre lo que
activa Pro. **Se confirma en la factura** con las consultas ya hechas. Asi, 40.000 rutas al mes cuestan
unos USD 150 y 100.000 unos USD 450, sin contar el mapa web.

### Terminos que afectan el diseno

[Acuerdo general](https://cloud.google.com/maps-platform/terms) (AG) y
[condiciones por servicio](https://cloud.google.com/maps-platform/terms/maps-service-terms) (CS).

| Tema | Que implica para MOBI | Clausula |
|---|---|---|
| **Voz** | No se puede pasar contenido de Google a voz sintetizada, ni siquiera los tiempos. Afecta a usuarios ciegos. No dice si el lector de pantalla del telefono cuenta | AG 3.2.3(a)(iv) y (c)(vi) |
| Mapa | Se permite sin mapa, pero no junto con uno que no sea de Google; el AG dice "con o cerca de" | CS 20.1 y 20.2, AG 3.2.3(e) |
| Cache | Solo coordenadas, hasta 30 dias, y los `place_id`. No hay excepcion para duraciones, asi que un cache corto compartido no esta permitido | CS 20.3, AG 3.2.3(b) |
| Modelos | No se puede entrenar, probar ni validar modelos con sus datos | AG 3.2.3(c)(vii) |
| Comparaciones publicas | Quien publique una comparacion debe incluir lo necesario para repetirla | AG 3.2.4 |
| App | Exige terminos de uso y politica de privacidad publicos, y atribucion visible | [Politicas](https://developers.google.com/maps/documentation/routes/policies) |

Las consultas de transporte publico solo aceptan fechas entre 7 dias atras y 100 dias adelante.

### Trafico en la zona piloto (2026-12-23)

18 consultas en carro sobre cinco alimentadoras y la autopista ([resultado](../resultados/trafico-google.md)):

- **Hay datos en vivo en las cinco vias**, con el estado por tramo (normal, lento, trancon).
- **La prevision por hora casi no distingue pico de valle** en esas vias (en la autopista si): sirve para
  "ahora", no para planear un viaje futuro. Se probo una sola fecha (13 de enero) y dos horas; lo de "ahora" es de un 23 de diciembre en la manana.
- Es tiempo en carro: Google no aplica trafico al transporte publico, asi que no predice la llegada de un bus.

**Propuesta:** mostrar la capa de trafico del mapa de Google (alternativa A), que no usa Routes, y no integrar
Routes para trafico mientras MOBI no ofrezca tramos en carro o taxi.

### Por resolver

1. **La planilla `revision-viajes.csv` tiene itinerarios de Google**: por eso es local y se borra al
   terminar la revision. Los informes versionados solo dicen si Google cubre cada viaje.
2. Preguntas para Google: si el lector de pantalla del sistema cuenta como voz sintetizada, y si se
   admite un tiempo en texto en la misma pantalla que un mapa OSM.
3. Confirmar en la factura el SKU de transporte publico.
