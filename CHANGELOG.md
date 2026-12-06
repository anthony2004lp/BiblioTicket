# Historial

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
