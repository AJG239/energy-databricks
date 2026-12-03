# ADR 0004: Guardar el tiempo en UTC y añadir la fecha local

- Estado: Aceptado
- Fecha: 2026-12-03

## Contexto

La API de REE devuelve cada instante en hora local de Madrid con su desfase (`2025-10-26T02:00:00.000+02:00`). En España peninsular hay dos cambios de hora al año:

- Último domingo de marzo: el día tiene 23 horas (de 01:00+01:00 se pasa a 03:00+02:00).
- Último domingo de octubre: el día tiene 25 horas; la 02:00 aparece dos veces, una con `+02:00` y otra con `+01:00`.

En silver la clave es `widget + indicador + instante`, así que el instante tiene que ser único. Además, los datos diarios (generación) vienen a medianoche hora local, y en gold hay que agruparlo todo por día.

## Alternativas consideradas

1. Guardar la hora local sin desfase: permite leerlo directamente; sin embargo, encontraríamos datos con la misma clave pero con distinto valor en octubre, mientras que en marzo nos faltaría un valor por ese cambio horario. 
2. Guardar el texto original con su desfase: nos permite mantener toda la información pero no se puede ordenar ni calcular con él, y el mismo instante puede escribirse de varias formas, así que compararlo como texto falla.
3. Guardar en UTC (timestamp) y añadir la fecha local: nos permite tener cada instante como único; todos los días tienen 24 horas UTC; se ordena y calcula sin trucos. Lo único es que no se lee directamente como hora española; hay que convertir al presentar.

## Decisión

Se elige la alternativa 3:

- `ts_utc` (TIMESTAMP): el instante convertido a UTC a partir del desfase que trae cada dato. Forma parte de la clave de silver.
- `fecha_local` (DATE): el día en hora de Madrid, para agrupar por días y para los datos diarios.
- La conversión a hora local se hace solo al presentar (gold, dashboard).

## Consecuencias

### Ventajas
- La clave es única incluso el día de 25 horas: las dos "02:00" del 26/10/2025 quedan como 00:00 y 01:00 UTC.
- Permite comprobación: la demanda de silver tiene **34.152 filas = 1.423 días × 24 horas** exactas, sin huecos ni duplicados, cambios de hora incluidos (actualmente).
- Los datos diarios caen en su día gracias a `fecha_local` (la generación del 01/01/2025 tiene `ts_utc` = 31/12/2024 23:00, pero `fecha_local` = 01/01/2025).

### Desventajas
- Hay que convertir a hora local para mostrar los datos.
- Agrupar por la fecha de `ts_utc` daría días desplazados: hay que usar siempre `fecha_local`.
- Los días de cambio de hora siguen teniendo 23 o 25 horas **locales**; al calcular totales diarios en gold hay que tenerlo en cuenta (un día de 25 h consume más).