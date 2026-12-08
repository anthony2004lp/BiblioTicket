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
- Administración de catálogos con uso por ticket, corrección, habilitación y borrado seguro.
- Temas claro/oscuro, atajos y ejecutable PyInstaller para Windows.

## Requisitos

- Entorno objetivo de la construcción: Windows 11 de 64 bits. La validación en un equipo limpio queda pendiente.
- Python 3.12–3.15 para desarrollo.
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

### Rutas largas en Windows

PySide6 instala archivos QML cuya ruta supera los 260 caracteres cuando el proyecto vive en una carpeta profunda (por ejemplo, dentro de OneDrive). Si `pip install` falla con `No such file or directory` y el aviso de `enable-long-paths`, hay dos salidas:

1. Habilitar rutas largas en Windows (requiere administrador) y reinstalar:
   ```powershell
   Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' LongPathsEnabled 1
   ```
2. Sin permisos de administrador, crear el entorno en una ruta corta y enlazarlo al proyecto:
   ```powershell
   py -m venv C:\BiblioTicket-venv
   C:\BiblioTicket-venv\Scripts\python.exe -m pip install -c requirements-dev.lock -e ".[dev]"
   cmd /c mklink /J .venv C:\BiblioTicket-venv
   ```
   El comando de inicio sigue siendo `.\.venv\Scripts\python.exe -m biblioticket`.

El primer inicio muestra una bienvenida y pide una carpeta local vacía o un almacén existente. La ruta y el tema se guardan en `%LOCALAPPDATA%\BiblioTicket\preferencias.ini`. Para elegir otro almacén:

```powershell
.\.venv\Scripts\python.exe -m biblioticket --seleccionar
```

## Uso rápido

1. **Inicio**: atienda los casos por revisar, urgentes y recordatorios vencidos. Abra un indicador para ver los tickets de su periodo en la lista filtrada. El desglose de estados y categorías aparece debajo de la actividad reciente.
2. **Tickets**: cree, filtre, ordene, abra el detalle con Enter o doble clic y adjunte evidencias (DOCX, XLSX, PNG, JPG o WEBP). Use **Más filtros** para criterios adicionales y **Vistas** para acceder a **Por revisar**, **Urgentes abiertos** y **Sin evidencia**, o guardar sus propios filtros y orden. Dentro de Tickets, la búsqueda superior conserva los filtros activos. Desde otra sección, abre una búsqueda nueva. Encontrará la papelera y otras operaciones en **Más acciones** después de seleccionar un ticket.
3. **Importar**: escanee carpetas históricas y revise los casos seleccionados. En la confirmación, indique cuáles están resueltos y consulte qué casos quedarán por revisar o podrán entrar en la biblioteca. Revise el contenido antes de activar la autorización para la biblioteca. Puede importar casos resueltos sin incorporarlos al asistente. Las combinaciones con tickets existentes se validan desde el ticket ya importado.
4. **Biblioteca**: valide resoluciones reutilizables, cree procedimientos y plantillas. En el editor de tickets, **Usar plantilla** permite previsualizar el texto y aplicarlo a Solicitud, Diagnóstico o Resolución. Confirme el reemplazo si el campo ya contiene texto y use **Guardar** para registrar el cambio.
5. **Asistente IA**: formule una consulta; se usan solo fuentes validadas y se muestran sus códigos.
6. **Recordatorios**: añada avisos locales vinculados a un ticket.
7. **Reportes**: consulte la vista previa y exporte Excel. **Exportar vista** desde Tickets lleva los filtros y el orden a Reportes y exporta todas las páginas de resultados. Use **Usar filtros de Reportes** para volver a los criterios de esa sección.
8. **Administración**: corrija, habilite, deshabilite o elimine categorías, solicitantes, etiquetas, plantillas y procedimientos. Cada registro muestra cuántos tickets lo usan; si está en uso, el sistema impide el borrado y propone deshabilitarlo para conservar el historial. El botón **Catálogos** de Tickets abre esta sección en la pestaña de categorías.
9. **Configuración**: ajuste tema, límite de imagen, IA, respaldos y diagnóstico.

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

La suite cubre evidencias, filtros responsivos, la migración 0006 y la aprobación independiente de fuentes al importar.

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
