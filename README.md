# Archimago

**Archimago** es una aplicación de escritorio para Linux que organiza archivos de una carpeta en subcarpetas según su **tipo/extensión** o por **categoría**. Está pensada para poner orden rápido en carpetas como *Descargas* sin perder control: muestra una vista previa antes de mover/copiar y permite deshacer la última organización.

> Estado: app funcional para uso local. Probada en Linux con Python + GTK 3.

## Características

- **Selección de carpeta** a organizar (ruta manual o selector “Examinar…”).
- **Arrastrar y soltar** una carpeta en la ventana para seleccionarla.
- **Vista previa antes de aplicar** (no modifica archivos hasta confirmar).
- **Selección por archivo** en la vista previa:
  - marcar/desmarcar archivos individuales
  - marcar todo
  - desmarcar todo
  - invertir selección
- **Filtro rápido en la vista previa** por nombre, carpeta destino o estado.
- **Modos de acción**:
  - **Mover** (recomendado)
  - **Copiar** (mantiene los originales)
- **Organización por**:
  - **Extensión**: `PDF/`, `JPG/`, `XLSX/`, `SIN_EXTENSION/`
  - **Categoría**: `Documentos/`, `Imagenes/`, `Audio/`, `Video/`, `Comprimidos/`, `Codigo/`, etc. (si no se reconoce, usa la extensión)
- **Subcarpetas por fecha** (opcional, según fecha de modificación):
  - sin fecha
  - por año (`2026`)
  - por año-mes (`2026-04`)
- **Manejo de conflictos** cuando ya existe un archivo con el mismo nombre en destino:
  - renombrar con sufijo (`archivo (1).ext`) — por defecto
  - omitir
  - sobrescribir (con advertencia)
- **Filtros de organización**:
  - incluir subcarpetas (modo recursivo)
  - incluir archivos ocultos
  - procesar solo ciertas extensiones (ej. `pdf, jpg, png`)
  - excluir extensiones (ej. `iso, tmp`)
- **Resumen dinámico**: cantidad seleccionada, tamaño total y carpetas destino.
- **Barra de progreso** al organizar y al deshacer.
- **Deshacer última organización** (solo en modo **Mover**):
  - restaura archivos a su ubicación original
  - limpia carpetas vacías dejadas por esa operación
- **Limpieza opcional de carpetas vacías** al organizar (útil en modo mover/recursivo).
- **Modo claro/oscuro** con interruptor en la interfaz.
- **Persistencia de configuración** (carpeta, opciones, tema y tamaño de ventana).
- **Botón “Abrir carpeta”** para inspeccionar rápidamente el resultado.

## Requisitos

- Linux
- Python 3.10+ (recomendado)
- GTK 3
- PyGObject (`gi`)

## Instalación (Linux)

### 1) Clonar el repositorio

```bash
git clone <URL_DEL_REPOSITORIO>
cd <NOMBRE_DEL_REPOSITORIO>
```

### 2) Instalar dependencias del sistema

Archimago usa GTK 3 mediante PyGObject. En la mayoría de distribuciones se instala desde los paquetes del sistema (no por `pip`).

#### Fedora

```bash
sudo dnf install python3 python3-gobject gtk3
```

#### Debian / Ubuntu

```bash
sudo apt update
sudo apt install python3 python3-gi gir1.2-gtk-3.0
```

#### Arch Linux

```bash
sudo pacman -S python python-gobject gtk3
```

> Nota: el nombre exacto de los paquetes puede variar ligeramente según la distro.

## Uso

Ejecuta la app desde la raíz del proyecto:

```bash
python3 app.py
```

Si estás dentro de un workspace y la app está en una subcarpeta:

```bash
python3 organizador-archivos/app.py
```

### Flujo recomendado

1. Selecciona la carpeta a organizar (o arrástrala a la ventana).
2. Ajusta opciones (modo mover/copiar, extensión/categoría, fecha, conflictos, filtros).
3. Pulsa **Previsualizar**.
4. Revisa la lista y marca/desmarca archivos si es necesario.
5. Pulsa **Organizar archivos**.
6. Si usaste modo **Mover** y quieres revertir, pulsa **Deshacer última organización**.

## Ejemplos de organización

### Por extensión (por defecto)

```text
Descargas/
├── PDF/
├── JPG/
├── XLSX/
└── SIN_EXTENSION/
```

### Por categoría

```text
Descargas/
├── Documentos/
├── Imagenes/
├── Audio/
├── Video/
└── Comprimidos/
```

### Por categoría + año-mes

```text
Descargas/
├── Documentos/
│   └── 2026-04/
├── Imagenes/
│   └── 2026-03/
└── Video/
    └── 2026-04/
```

## Configuración y datos locales

Archimago guarda información local para mejorar la experiencia:

- **Configuración de la app** (opciones, tema, tamaño de ventana):
  - `~/.config/organizador-archivos/config.json`
- **Registro de la última organización** (usado por “Deshacer”, solo modo mover):
  - `~/.local/share/organizador-archivos/last_run.json`

## Estructura del proyecto

```text
.
├── app.py          # Interfaz gráfica (GTK 3)
├── organizer.py    # Lógica de análisis, organización y deshacer
└── README.md       # Documentación
```

## Notas importantes y seguridad

- La vista previa **no modifica archivos**; los cambios se aplican solo al confirmar.
- La acción **Deshacer** está disponible para la **última organización en modo Mover**.
- En modo **Copiar**, no se mueve el original (y no hay “deshacer” porque no se realizó un movimiento).
- La opción **Sobrescribir** reemplaza archivos existentes en destino: úsala con cuidado.
- Recomendación: prueba primero con una carpeta de prueba/copia antes de usarla sobre carpetas importantes.
- El proyecto no genera ejecutables ni instaladores automáticamente; se ejecuta con Python.

## Solución de problemas

### La app no inicia por `gi` / GTK

Asegúrate de tener instalados PyGObject y GTK 3 con los paquetes del sistema (ver sección de instalación).

### No aparecen algunas opciones en la UI

Cierra completamente la app y vuelve a abrirla para cargar la versión actual del código.

### “Deshacer” no está disponible

- Solo funciona para la **última** organización realizada en modo **Mover**.
- Si se eliminó o movió el archivo de registro, no se podrá deshacer automáticamente.

## Roadmap (ideas futuras)

- Reglas personalizadas por extensión/categoría
- Perfiles de organización guardados
- Historial de ejecuciones
- Vista tipo árbol por carpetas destino
- Empaquetado (Flatpak/AppImage) cuando la app esté validada

## Contribuir

Las contribuciones son bienvenidas.

1. Haz un fork del repositorio
2. Crea una rama (`git checkout -b feature/mi-mejora`)
3. Realiza tus cambios
4. Haz commit (`git commit -m "Describe tu mejora"`)
5. Haz push a tu rama
6. Abre un Pull Request

## Licencia

Este proyecto aún no define una licencia. Si planeas publicarlo en GitHub, agrega un archivo `LICENSE` (por ejemplo MIT, GPL-3.0, etc.) según cómo quieras compartirlo.
