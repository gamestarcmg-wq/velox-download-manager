# Velox Download Manager

Gestor de descargas para Windows: descargas multi‑conexión, que se reanudan solas y
nunca pierden lo ya descargado. Incluye una extensión para Chrome, Edge, Brave, Opera y Vivaldi
que envía automáticamente las descargas del navegador a Velox.

## Instalación

### Con el instalador (recomendado)
1. Descarga **`VeloxSetup-<versión>.exe`** de
   [GitHub Releases](https://github.com/gamestarcmg-wq/velox-download-manager/releases/latest)
   (o usa el de la carpeta `dist`).
2. Sigue el asistente: **Siguiente → Instalar**. No pide permisos de administrador; se instala
   solo para tu usuario en `%LOCALAPPDATA%\Programs\Velox Download Manager`.
3. En el paso **Navegadores** aparecen los navegadores que tienes (Chrome, Edge, Brave, Opera,
   Vivaldi). En cada uno pulsa **Conectar**: se abre su página de extensiones y la ruta queda
   copiada. Luego:
   - activa **Modo de desarrollador**;
   - pulsa **Cargar descomprimida**;
   - pega la ruta (Ctrl+V) y elige la carpeta.

   El instalador marca **Conectado** en cuanto la extensión responde. Los navegadores no permiten
   que un programa active solo una extensión que no esté en su tienda oficial, por eso este paso
   se hace a mano una sola vez.

También puedes conectar navegadores después: en Velox, haz clic abajo a la derecha en
**Extensión del navegador no detectada · Conectar** (o en **Opciones → Navegador**).

El instalador:
- crea los accesos directos (escritorio y menú Inicio) y, si lo eliges, inicia Velox con Windows;
- registra Velox en **Configuración → Aplicaciones → Aplicaciones instaladas**, desde donde se
  desinstala.

**Desinstalar:** desde *Aplicaciones instaladas* → Velox Download Manager → Desinstalar.
- Borra el programa, sus accesos directos y su registro.
- Tus archivos descargados nunca se borran.
- Opcionalmente borra también tus ajustes y la lista de descargas.

**Para instalar en varios PC sin preguntas**, en PowerShell:

```powershell
VeloxSetup-1.2.0.exe --silent [--dir RUTA] [--no-desktop] [--no-startmenu] [--startup] [--launch]
```

## Actualizaciones

Velox busca versiones nuevas en GitHub al abrirse (como mucho cada 12 horas). Si hay una:
1. Muestra un aviso arriba con **Ver y actualizar**. La ventana tiene las novedades y los botones
   **Actualizar ahora**, **Más tarde** u **Omitir esta versión**.
2. **Actualizar ahora** descarga el instalador y comprueba que la firma, el tamaño y el SHA‑256
   coincidan con los publicados.
3. Velox se cierra, se actualiza en una ventana pequeña y vuelve a abrirse. Las descargas en curso
   continúan solas.

Se desactiva o se fuerza en **Opciones → General** (**Buscar actualizaciones**).

**Seguridad:** cada versión va firmada (RSA‑3072). Velox rechaza cualquier archivo que no esté
firmado con la llave privada, que solo está en el PC del autor en
`%USERPROFILE%\.velox-release\update_key.pem` y nunca se sube a GitHub.
**Haz una copia de seguridad de esa carpeta:** sin ella no se pueden publicar actualizaciones
para los Velox ya instalados.

### Publicar una versión nueva
1. Sube el número en `velox\utils.py` (`VERSION = "1.2.0"`).
2. Ejecuta:

   ```powershell
   python tools\release.py --notes "Qué cambió en esta versión"
   ```

El comando compila el instalador, crea y firma `latest.json` y los publica en GitHub Releases
con `gh`. Los Velox instalados lo detectan solos.

### Crear el instalador de nuevo (si cambias el código)
Doble clic en **`Crear instalador.bat`**. Necesita Python y descarga PyInstaller si falta.
Deja el resultado en `dist\VeloxSetup-<versión>.exe`. La versión se cambia en
`velox\utils.py` (`VERSION`).

### Sin instalar (para desarrollo)
Doble clic en **`Iniciar Velox.bat`**. En ese caso, la extensión se carga desde la
carpeta `extension` de este proyecto.

## Qué hace

| Función | Detalle |
|---|---|
| Multi‑conexión | Divide el archivo en hasta 32 partes (8 por defecto) y las descarga a la vez. Cuando una parte termina, ayuda a la más lenta. |
| Nunca pierde el progreso | Guarda un punto seguro en disco cada 2 s. Si se corta Internet reintenta solo; si se cierra el programa o se apaga el PC, continúa donde quedó al volver a abrirlo. |
| Comprobación al reanudar | Si el archivo cambió en el servidor, lo avisa y reinicia para no dejar un archivo corrupto. |
| Enlaces caducados | Clic derecho → **Actualizar dirección de descarga** para pegar un enlace nuevo sin perder lo descargado. |
| Cola | Límite de descargas simultáneas; las demás esperan en cola. |
| Límite de velocidad | Para seguir navegando o jugando mientras descarga. |
| Categorías | Videos, Música, Programas, Comprimidos, Documentos, Imágenes, Juegos y General, cada una en su subcarpeta. |
| Archivos enormes | Reserva el espacio al instante (sirve para juegos de 50 GB o más) y comprueba que haya espacio libre. |
| Cookies y sesión | La extensión envía las cookies del sitio, así funcionan descargas que piden iniciar sesión. |
| Se abre solo | Si Velox está cerrado y pulsas una descarga, el navegador lo abre (con `VeloxHost.exe`, por mensajería nativa) y le pasa la descarga. |
| Al frente | Al pulsar una descarga en el navegador, la ventana de Velox aparece delante de todo con el foco, aunque esté minimizado. |
| Extras | Menú «Descargar con Velox» al hacer clic derecho, detección de enlaces copiados (opcional), inicio con Windows, avisos al terminar, búsqueda y ordenación. |

## Atajos
- `Ctrl+N`: añadir URL · `Ctrl+V` (en la lista): pegar enlace · `Supr`: eliminar
- Doble clic: abrir el archivo (si terminó) o ver el progreso detallado.

## Dónde se guardan las cosas
- Descargas: `Descargas\Velox\<Categoría>` (se cambia en **Opciones**).
- Programa instalado: `%LOCALAPPDATA%\Programs\Velox Download Manager` (la extensión está en su subcarpeta `extension`).
- Lista de descargas y opciones: `%APPDATA%\VeloxDM`.
- Mientras descarga, el archivo se llama `nombre.ext.velox`; al terminar se renombra.

## Pruebas
`python tests\test_engine.py` comprueba la descarga multi‑conexión, la pausa, un corte de
red, el cierre del programa a mitad de descarga, los servidores sin reanudación y los de tamaño
desconocido, verificando cada archivo byte a byte (SHA‑256).

## Límites conocidos
- Algunos sitios generan la descarga con un formulario (POST) o un enlace `blob:`; esas
  las sigue descargando el navegador.
- Los servidores que no permiten reanudar (pocos) descargan con una sola conexión y, si se
  corta, empiezan de nuevo. Velox lo avisa antes de empezar.
- Los videos en streaming (YouTube, etc.) no son archivos descargables y no se capturan.
