# BiblioTicket

Aplicación de escritorio local para Windows que centraliza tickets de Mesa de Ayuda, importa históricos, conserva una biblioteca de conocimiento validada y ofrece un asistente IA opcional que nunca sale del equipo.

SQLite es la fuente de verdad. La interfaz usa PySide6. La IA se conecta únicamente a Ollama en loopback y solo cuando el usuario la invoca.

## Alcance implementado

- Almacén local configurable, bloqueo exclusivo, migraciones Alembic y respaldos verificables.
- Tickets con catálogos de tres niveles, solicitantes, estados, prioridades, evidencias, Markdown, historial y papelera.
- Importación de carpetas históricas TXT/MD con previsualización, duplicados, lotes, originales y reversión.
- Dashboard con KPIs conciliados, búsqueda FTS5, filtros combinables, paginación y orden.
- Biblioteca con validación humana, procedimientos, plantillas, favoritos y casos similares.
- Asistente IA local bajo demanda, con recuperación híbrida, fuentes citadas, cancelación y fallback textual.
- Reportes Excel con criterios y celdas seguras, recordatorios locales, backup automático/manual y restauración.
- Temas claro/oscuro, atajos y ejecutable PyInstaller para Windows.

## Requisitos

- Entorno objetivo de la construcción: Windows 11 de 64 bits. La validación en un equipo limpio queda pendiente.
- Python 3.12–3.14 para desarrollo.
- Espacio local y permisos de escritura en la carpeta del almacén.
- Ollama es opcional. Sin él, todo el resto de la aplicación sigue operativo.

## Instalación para desarrollo

En PowerShell, desde la raíz del proyecto:

```powershell
py -m venv .venv
py -m pip --python .venv install -c requirements-dev.lock -e ".[dev]"
.\.venv\Scripts\python.exe -m biblioticket
```

También puede usarse `uv`:

```powershell
uv venv .venv
uv pip install -r requirements-dev.lock --python .venv\Scripts\python.exe -e .
.\.venv\Scripts\python.exe -m biblioticket
```

El primer inicio muestra una bienvenida y pide una carpeta local vacía o un almacén existente. La ruta y el tema se guardan en `%LOCALAPPDATA%\BiblioTicket\preferencias.ini`. Para elegir otro almacén:

```powershell
.\.venv\Scripts\python.exe -m biblioticket --seleccionar
```

## Uso rápido

1. **Inicio**: revise KPIs, actividad reciente y recordatorios vencidos.
2. **Tickets**: cree, filtre, ordene, abra el detalle, adjunte evidencias (DOCX, XLSX, PNG, JPG o WEBP) o envíe a papelera.
3. **Importar**: escanee carpetas históricas, revise la previsualización y confirme el lote.
4. **Biblioteca**: valide resoluciones reutilizables, cree procedimientos y plantillas.
5. **Asistente IA**: formule una consulta; se usan solo fuentes validadas y se muestran sus códigos.
6. **Recordatorios**: añada avisos locales vinculados a un ticket.
7. **Reportes**: exporte Excel con los filtros aplicados.
8. **Configuración**: ajuste tema, límite de imagen, IA, respaldos y diagnóstico.

Atajos: `Ctrl+N` nuevo ticket, `Ctrl+F` búsqueda global, `Ctrl+Shift+I` importar, `Ctrl+S` guardar en formularios.

## IA local opcional

La aplicación espera Ollama en `http://127.0.0.1:11434`. En **Configuración → Inteligencia artificial local** puede indicar:

- Modelo generativo, por ejemplo `qwen3:4b`.
- Modelo de embeddings opcional, por ejemplo `nomic-embed-text:latest`.
- Contexto y tiempo máximo.

La aplicación **no descarga modelos** y rechaza endpoints que no sean `127.0.0.1`, `localhost` o `::1`. La indexación semántica es explícita. Si Ollama no está disponible, la búsqueda textual y el CRUD siguen funcionando.

## Respaldos y restauración

- **Crear respaldo ahora** genera un ZIP con snapshot SQLite, archivos de negocio y manifiesto SHA-256.
- El respaldo diario se ejecuta al iniciar si hay un destino configurado.
- La retención inicial es de 7 diarios y 4 semanales, configurable; nunca elimina el más reciente.
- **Restaurar desde ZIP** extrae y verifica en una carpeta nueva. Nunca sobrescribe el almacén activo.
- Para usar una restauración, cierre la aplicación y arranque con `--seleccionar` eligiendo la carpeta restaurada.

Guarde los respaldos en un medio protegido y autorizado. Un respaldo en el mismo disco no protege ante pérdida física.

## Verificación

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
Remove-Item Env:QT_QPA_PLATFORM
```

La suite actual reúne 46 pruebas, incluidas las regresiones de evidencias, filtros responsivos y migración 0006. Consulte `docs/PLAN_PRUEBAS.md` para el detalle.

## Empaquetado

```powershell
.\packaging\build.ps1
.\dist\BiblioTicket\BiblioTicket.exe
```

El ejecutable se genera en `dist\BiblioTicket`. El paquete incluye `alembic.ini` y `migrations/`; el almacén del usuario queda fuera de `dist`.

## Privacidad y datos

- No hay login propio: la seguridad depende de la sesión y los permisos de Windows.
- No se usa telemetría, nube, IA externa ni sincronización.
- No versione tickets, bases, evidencias, respaldos, registros ni preferencias personales.
- Use datos reales solo con autorización de la empresa y revise la política de retención.
- SQLite no cifra por defecto; considere el cifrado del volumen si la política lo exige.

## Documentación

- `docs/MANUAL_USUARIO.md`
- `docs/ARQUITECTURA.md`
- `docs/BASE_DE_DATOS.md`
- `docs/PLAN_PRUEBAS.md`
- `docs/SEGUIMIENTO_IMPLEMENTACION_BIBLIOTICKET.md`
- `docs/MATRIZ_CUMPLIMIENTO_BIBLIOTICKET.md`
- `docs/INFORME_FINAL_IMPLEMENTACION_BIBLIOTICKET.md`
- `docs/ENTREGA_PARA_CODEX.md`
- `docs/PLAN_MAESTRO_IMPLEMENTACION_BIBLIOTICKET.md`
