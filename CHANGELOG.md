# Historial

## 2026-12-07 — Sección de Administración

La nueva sección **Administración** reúne cuatro catálogos en pestañas: categorías (principal → tipo → subtipo en árbol con uso y estado), solicitantes, etiquetas y plantillas/procedimientos. Cada pestaña muestra cuántos tickets usan el registro y permite corregir, habilitar o deshabilitar y eliminar.

La eliminación respeta el historial: una categoría con subcategorías o tickets, un solicitante con tickets y una etiqueta asignada no se borran; el sistema explica el motivo y propone deshabilitarlos. Las plantillas se eliminan con confirmación y los procedimientos se retiran de la biblioteca conservando su trazabilidad. Renombrar una etiqueta a un nombre existente se rechaza con un mensaje claro.

El botón «Catálogos» de Tickets ahora abre Administración → Categorías; el editor de tickets conserva su diálogo rápido. No hubo cambios de esquema.

Verificación con datos sintéticos en el entorno virtual: pasan 85 pruebas y Ruff no reportó hallazgos.

## 2026-12-07 — Fecha de registro con hora y revisión de resueltos

La fecha de registro usa el mismo formato que la de resolución: `DD/MM/AAAA HH:MM` y `DD/MM/AAAA` cuando el dato no trae hora. Al crear un ticket con la fecha vacía, se guarda el momento exacto en que se pulsa **Guardar ticket** en lugar de la fecha a medianoche. Los filtros por rango comparan solo el día, así que un ticket registrado hoy a las 14:31 sigue apareciendo al filtrar hasta hoy.

Un ticket **Resuelto** con nombre, solicitud, subtipo y resolución ya no queda como «por revisar» cuando solo le falta la fecha de registro. La regla vive en `needs_review` y la revisión 0007 recalcula la marca de los registros existentes, de modo que la tarjeta «Por revisar / clasificar» refleja trabajo pendiente real y no históricos ya cerrados. Los importados con clasificación o resolución incompletas siguen marcados.

El almacén se actualizó a la revisión 0007 con respaldo previo. Verificación con datos sintéticos en el entorno virtual: pasan 77 pruebas y Ruff no reportó hallazgos.

## 2026-12-07 — Fechas legibles en detalle, reporte y Markdown

La fecha de resolución dejaba de mostrarse como marca de tiempo cruda (`2026-12-07T16:40:58.845564+00:00`) y aparecía con microsegundos y desplazamiento UTC en el detalle del ticket, en el Excel exportado y en `ticket.md`. Ahora se presenta como `07/12/2026 11:40`, en la hora local del equipo, y como `07/12/2026` cuando el dato solo tiene fecha. El mismo formato se aplica a Creado, Actualizado, En papelera desde y a la columna Última modificación de la tabla.

El valor guardado en SQLite no cambia: se conserva el ISO completo y solo se transforma al presentarlo. La lectura de fechas al importar acepta ISO, `DD/MM/AAAA` y `DD/MM/AAAA HH:MM`, lo que corrige además un caso que descartaba la fecha de resolución con una advertencia al revisar un ticket resuelto. Sin cambios de esquema ni migración.

Verificación con datos sintéticos en el entorno virtual. Pasan 68 pruebas y Ruff no reportó hallazgos.

## 2026-12-07 — Selector compacto de solicitantes

El catálogo muestra hasta seis sugerencias a la vez, con desplazamiento y datos de identificación en una segunda línea. Elegir por clic o con las flechas y Enter rellena nombre, empresa, usuario y correo en el editor.

Verificación con datos sintéticos. Pasaron 57 pruebas y Ruff quedó limpio. Nueve pruebas de interfaz también pasaron al 125 % de escala con Qt sin pantalla.

## 2026-12-07 — Vistas guardadas, Excel desde Tickets y plantillas en el editor

Tickets incluye tres vistas predefinidas y guarda filtros y orden por almacén en las preferencias locales. **Exportar vista** abre Reportes con los criterios de Tickets y exporta todas las coincidencias en ese orden. El editor permite previsualizar una plantilla activa y aplicar su texto a Solicitud, Diagnóstico o Resolución con confirmación cuando el campo ya contiene texto.

Pytest aprobó las 56 pruebas con datos sintéticos y Ruff no reportó hallazgos. Nueve pruebas de interfaz también pasaron al 125 % de escala en Qt sin pantalla. La verificación incluye conservar un Excel anterior cuando falla una nueva exportación.

La repetición del benchmark con 10 000 tickets dio un p95 de 81,0 ms para el resumen general, 59,7 ms para el resumen filtrado y 24,4 ms para la lista con FTS y prioridad.

## 2026-12-07 — Inicio orientado a pendientes y métricas en SQLite

Inicio da prioridad a la revisión de históricos, los urgentes, los recordatorios vencidos y la actividad reciente. Inicio y la vista previa de Reportes calculan sus indicadores en trabajadores Qt y muestran el resultado del último filtro solicitado. Las métricas se agregan en SQLite y la navegación hacia Tickets evita repetir la consulta de la tabla.

Prueba local con Intel Core i7-1355U, Python 3.15.2 y SQLite 3.53.4. Se usaron 10 000 tickets sintéticos, una ejecución de calentamiento y 25 mediciones por consulta. Los valores son p95 de la consulta, en milisegundos.

| Consulta | Antes | Después |
|---|---:|---:|
| Resumen general | 697,7 | 85,6 |
| Resumen filtrado por fecha y estado | 210,8 | 60,5 |
| Lista de Tickets con FTS y prioridad | 24,4 | 24,9 |

Pytest aprobó 53 pruebas. Las cinco pruebas de navegación, lecturas y diseño compacto también pasaron al 125 % de escala en Qt sin pantalla. Ruff no reportó hallazgos.

## 2026-12-07 — Confirmación de históricos y navegación de Tickets

La importación muestra qué casos requieren revisión y solicita una autorización aparte para compartir fuentes con la biblioteca local. En Tickets, la búsqueda conserva los filtros de la vista actual, la paginación informa el rango visible y los filtros avanzados y acciones secundarias se agrupan para dar más espacio a la tabla.

Verificación con datos sintéticos en el entorno virtual. Pytest aprobó 52 pruebas con Qt sin pantalla, también al 125 % de escala. Ruff no reportó hallazgos. La revisión visual en un escritorio Windows queda pendiente.

## 2026-12-06 — Resolución declarada al importar

El asistente de importación pregunta, por lote, si los casos están todos resueltos, solo algunos (con lista de verificación) o ninguno. Los casos resueltos y completos se validan automáticamente en la biblioteca que consulta el asistente local; los que carecen de resolución o clasificación quedan para revisión y el informe del lote muestra el motivo de cada exclusión.

## 0.2.0 — Cierre de construcción · 2026-12-05

Filtros para históricos sin fecha y tickets sin evidencias, papelera independiente, favoritos y catálogos accesibles. Inicio desglosa los estados abiertos y las actividades por principal y tipo. Excel calcula el resumen con los mismos registros exportados. El asistente recupera procedimientos aprobados, comprueba las citas y presenta sugerencias de clasificación revisables. El cambio de ubicación copia y verifica el almacén. Se conserva el esquema 0005.


## 0.1.0 — Fundamentos

Primera instalación editable, selector y bloqueo del almacén, dos revisiones de esquema, temas persistentes y respaldo manual verificable. Alcance de las fases 0 y 1 del plan maestro.

## Revisión del primer inicio

Bienvenida antes del selector, ruta SQLite copiable y comprobación de integridad al abrir. El arranque recuerda la carpeta y protege un almacén configurado cuya base o disco desaparece. Las migraciones se ejecutan dentro de una transacción explícita bajo bloqueo del almacén.

## Fase 2 · núcleo de tickets

Migración automática 0003 desde fundamentos, catálogos editables, tickets con historial, etiquetas, evidencias, Markdown recuperable y papelera. El respaldo ahora coordina las escrituras y verifica las evidencias contra sus hashes en SQLite.

## Fase 3 · importador de históricos

Migración 0004, parser determinista TXT/MD, asistente por etapas, previsualización editable, detección de duplicados, lotes, copia verificada de originales, revisión pendiente y reversión con detección de conflictos. Las carpetas de origen nunca se modifican.

## Fase 4 · gestión y búsqueda

Migración 0005 con FTS5 de tickets y conocimiento, triggers de sincronización, dashboard conciliado, tabla paginada, filtros combinables, orden por columna, búsqueda global, atajos, temas y navegación lateral.

## Fase 5 · biblioteca

Validación humana de resoluciones, revocación, procedimientos, plantillas, favoritos, búsqueda textual y casos similares. Editar, reabrir, eliminar o retirar una fuente la excluye de inmediato.

## Fase 6 · IA local opcional

Adaptador Ollama loopback sin dependencias nuevas, embeddings en SQLite, recuperación híbrida FTS + coseno con RRF, contexto acotado, citas, cancelación, fallback textual y rechazo cuando no hay evidencia. Verificado con `qwen3:4b` y `nomic-embed-text:latest`.

## Fase 7 · administración

Reportes Excel con hoja de criterios y escape de fórmulas, exportación ZIP, recordatorios locales, respaldo automático/manual, retención, restauración verificada en carpeta nueva y diagnóstico de integridad, FTS y espacio.

## Fase 8 · estabilización

Suite de 39 pruebas, Ruff limpio, migración desde 0004, benchmark con 10 000 tickets sintéticos, ejecutable PyInstaller, manual de usuario y documentación de seguimiento, matriz e informe final. El piloto con datos reales y la validación en equipo limpio quedan pendientes de autorización.
