# Orbith en el teléfono: app de solo consulta

Fecha: 23-12-2026 · Estado: **aprobado el 23-12-2026**, con la maqueta en estilo «Órbita» · Versión prevista: 3.14.0

## 1. Qué es y para qué
Directivos, RRHH, observadores y moderadores quieren consultar Orbith fuera de la oficina: la plantilla, los
Informes RRHH, los Informes Inteligentes y la ficha de un trabajador. **Ningún dato de RRHH se modifica desde el teléfono.** Lo único que
se escribe son los informes propios: guardarlos en favoritos y compartirlos.

**Objetivos**
- Encontrar a un trabajador, o la cifra de una unidad, en pocos toques y sin ampliar la pantalla.
- Que cada cuenta vea lo mismo que en el PC, con las mismas cifras.
- Que una mejora de Orbith llegue a todos los teléfonos sin reinstalar.

**Fuera de esta versión:** crear o editar cualquier dato de RRHH, uso sin conexión, avisos
emergentes, huella o PIN, publicar en Google Play, aplicación propia para iPhone.

**Sería un fracaso si** una cifra no coincide con la del PC, si alguien ve una unidad que no le toca, o si desde el
teléfono se puede cambiar algo.

## 2. Lo que decidió el usuario
| Tema | Decisión |
|---|---|
| Forma | APK ligero que abre pantallas móviles de Orbith (opción A) |
| Quién entra | Todas las cuentas activas; se restringirá más adelante si hace falta |
| Permisos | Los del rol y los permisos que ya tiene cada cuenta |
| Primera pantalla | Igual para todos: buscador, cifras y gráficos |
| Navegación | Menú lateral (☰) |
| Ficha | Datos personales completos (dirección y teléfonos incluidos, sin tapar), datos del contrato, salario e histórico |
| «Ver datos» en el PC | Ventana de solo lectura con esos mismos datos, para los tres roles (Contratos, Bajas y Aspirantes) |
| Documentos | Contrato, modificación y movimiento de nómina en Word también desde el teléfono (fase 3) |
| Descargas | Todas, con aviso si llevan datos personales y registro en Auditoría |
| Contraseña | Como en el PC: al volver a abrir la app o tras 60 minutos sin uso |
| Informe Inteligente | Abrir plantillas rápidas, favoritos y compartidos; crear con asistente de cuatro pasos; guardar y compartir |
| Estilo | «Órbita» (`maqueta-app-movil.html`): cabecera oscura, anillo de ocupación con las unidades como planetas, hojas claras |
| Unidades | **Se eligen una o varias** en todos los filtros, con las mismas reglas que en el PC (apartado 4) |
| Unidades en Inicio | Las 8 con más plazas aprobadas, en el anillo y en el gráfico, y «Ver todas», que abre Plantilla |
| Escritura al buscar | No distingue mayúsculas ni tildes |
| Cierres | Igual que en el PC: Administrador y Moderador, no el Observador |
| Buscador | Activos primero y después las bajas, marcadas «Baja» con su fecha |
| Gráficos de Inicio | Solo tres: plazas por unidad, altas y bajas por mes, categoría ocupacional. Sin «Ver más gráficos» |
| Tablas anchas | Filas que se abren |
| Histórico en el PC | Corregirlo también en la 3.14.0 (apartado 10) |
| Meses | Información actual y meses cerrados |
| Teléfonos | Android personales y algún iPhone (por el navegador) |
| Permiso y VPN | Seguridad Informática lo autorizó; Orbith abre en un teléfono por la VPN (dicho por el usuario) |

## 3. Opciones consideradas
- **A. APK ligero + pantallas en Orbith (elegida).** Un solo programa que mantener. A cambio, cada pantalla se pide al servidor.
- **B. Aplicación independiente.** Más fluida, pero obliga a crear una entrada de datos para cada informe, a programar cada
  cambio dos veces y a reinstalar. Su ventaja (uso sin conexión) no la piden y dejaría datos en el teléfono.
- **C. Solo pantallas, sin APK.** Es la parte de A que usarán los iPhone.

## 4. Pantallas
El aspecto y el recorrido de cada pantalla son los de la maqueta aprobada: `maqueta-app-movil.html`, en esta misma carpeta.

| Menú | Qué contiene | Quién lo ve hoy en Orbith |
|---|---|---|
| Inicio | Buscador, filtro de unidades, cifras y gráficos del Dashboard | Todos |
| Plantilla | Unidad → departamento → cargo → ocupantes → ficha | Todos, con sus unidades |
| · Resumen | El panel del Gestor | Administrador y Observador |
| · Anexos 17, 17.1 y 17.2 | Cifras por unidad y lista de cada cifra | Todos, con sus unidades |
| · Cierres | Meses cerrados y su detalle | Administrador y Moderador |
| Informes | Los siete Informes RRHH | Todos, con sus unidades |
| Inteligente | Crear informe, mis favoritos, compartidos conmigo, plantillas rápidas | Todos |
| Mi perfil / Salir | Nombre, rol, unidades y versión | Todos |

Reglas de las pantallas:
- Si el rol no tiene un apartado, no sale en el menú, y su dirección tampoco abre.
- Las tablas anchas pasan a filas con lo importante; al tocar una se ve el resto. La página nunca se desplaza a los lados.
- Una cifra pulsable abre su lista, y cada persona de la lista abre su ficha. El botón Atrás de Android retrocede un paso.
- El botón de unidades y el del mes quedan en una sola línea bajo el título. Cada uno abre su propia hoja.
- El buscador acepta nombre, carné o expediente. Lo escrito viaja por POST, para que ningún carné quede en la dirección ni en
  los registros de Nginx. Muestra como máximo 30 resultados por página. Usa
  `core/busqueda.py`, que ya ignora mayúsculas y tildes.
- El salario de la ficha sale siempre a la vista, en tres líneas: escala, otros y total (cambiado el 24-12-2026; antes se pensó taparlo).
- Logo y colores de Orbith, con texto mínimo de 14 px y zonas de toque de 44 px. Solo tema claro.
- Páginas ligeras: sin la plantilla de escritorio, sin sondeos y con los gráficos después de las cifras.

**Elegir unidades (igual que `selector_unidades` en el PC)**
- Se marcan una o varias. Sin marcar ninguna se ve todo lo que la cuenta tiene permitido.
- Una unidad principal incluye sus subunidades. En la lista salen como «Incluida en…», y también se puede marcar una subunidad sola.
- Al buscar el nombre de una principal salen también sus subunidades. Aquí la búsqueda además ignora tildes.
- Los datos se piden una sola vez, al pulsar «Aplicar». «Cancelar» deja lo que había.
- La suma de subunidades y el recorte por permisos los hace el servidor, con las funciones que ya usa el PC. Si la dirección trae
  una unidad ajena, se ignora.
- La elección se conserva al pasar de una pantalla a otra y se borra al salir.
- El mes sigue siendo uno solo, como en el PC. Inicio no lo lleva: el Dashboard del PC solo tiene información actual.

**Asistente del Informe Inteligente**
1. Sobre qué (las cinco fuentes), unidades y mes. 2. Datos que se ven, con buscador y «los más usados». 3. Filtros. 4. Resumen.
- También admiten varios valores, como en el PC: los filtros «es alguno de» y «no es ninguno de», «Agrupar el resumen por» (un gráfico
  por cada uno) y «Cifras del resumen» (las tarjetas del PC).
- El orden de las filas y el desglose cruzado van en «Más opciones», plegado al final del paso 4. No salen en la maqueta.
- Compartir permite elegir varias personas. Cada una ve solo los datos de sus unidades.

## 5. Cómo se garantiza que solo consulta
1. Se entra por `/movil/entrar/`, con la cuenta de siempre y el mismo bloqueo por intentos fallidos. Esa sesión queda marcada **de teléfono**.
2. Una sesión de teléfono solo puede abrir una **lista cerrada** de direcciones: las de `/movil/`, salir, y los estáticos y fotos que
   usan. Todo lo demás se rechaza, incluido el panel de administración, aunque la cuenta sea de administrador. Lo que se
   añada a Orbith en el futuro queda fuera por defecto.
3. Dentro de `/movil/` ninguna vista guarda datos de RRHH. Las únicas que escriben son guardar en favoritos y compartir un informe
   propio, que usan las mismas reglas del PC. Hay una prueba automática que lo comprueba para cada rol.
4. Las sesiones del PC no cambian en nada.

Límite conocido: quien abra la dirección normal de Orbith en el navegador de su teléfono sigue entrando en la versión de
PC, igual que hoy. La app no puede ni pretende impedirlo.

## 6. Descargas
- Las mismas que existen hoy para esas pantallas (Excel, Word y PDF).
- Antes de una descarga con nombres, carnés o salarios sale un aviso con «Cancelar» y «Descargar». Si no está claro si un archivo
  lleva datos personales, se trata como si los llevara.
- Auditoría gana la acción **«Descarga desde el teléfono»**: quién, cuándo, qué documento, formato, periodo y unidades. No se
  guarda el contenido.
- El APK guarda el archivo en Descargas y ofrece abrirlo.

## 7. El APK
- Android 8 o posterior. Nombre «Orbith», con su logo, y pantalla completa.
- Dirección fija `https://orbith.eleccmg.une.cu/movil/`. No navega a ningún otro sitio.
- **Certificado:** el servidor usa uno autofirmado (`snakeoil`). El APK lleva la huella de ese certificado y acepta solo ese; ante
  cualquier otro no conecta y lo explica. Si Informática lo cambia, hay que repartir un APK nuevo. En iPhone sale el aviso del navegador.
- **Sin VPN o sin servidor:** «No se pudo conectar con Orbith. Revisa que tengas datos o wifi y acceso a la red de la
  empresa», con «Reintentar». No nombra la VPN porque con una línea corporativa no hace falta.
- No contiene parámetros de la VPN, usuarios ni contraseñas, y no guarda páginas ni permite copiar sus datos en la nube de Google.
- Borra la sesión al abrirse de nuevo. Si Android cierra la app por falta de memoria, también pedirá la contraseña.
- Se instala con el archivo `.apk`; Android pedirá permitir la instalación fuera de Google Play.
- **Clave de firma:** sin ella no se puede actualizar la app ya instalada. Se guarda con copia, fuera del repositorio.

## 8. Cómo se construye
- Aplicación Django nueva `movil`, con sus plantillas y su hoja de estilos. **No recalcula nada**: llama a las mismas funciones que el PC
  (`usuarios/alcance.py`, `strorganizativa/permisos.py`, `informes/fuentes.py`, `informes_anexo/resumen.py`, `cierres/cifras.py`,
  `informe_inteligente/motor.py`). Si un cálculo vive dentro de una vista, se saca a una función común sin cambiar su resultado.
- Sin tablas nuevas. Solo una migración, por la acción nueva de Auditoría.
- La ficha comprueba que el trabajador está en una unidad visible para la cuenta. Quien está de baja sigue el mismo alcance que en
  el listado de Bajas.
- El histórico de la ficha se limita del mismo modo, sin reutilizar tal cual la ventana del PC (ver apartado 10).
- Las exportaciones del Informe Inteligente funcionan hoy por formulario, y el APK solo puede descargar por dirección. En `/movil/` se
  piden por el número de favorito o de plantilla. Un informe sin guardar se deja en la sesión y se descarga con un número temporal.
- El proyecto Android va en una carpeta aparte, `Orbith-Movil`, junto a `Orbith-Manuales`. No entra en el paquete del servidor.
- `docs/` se excluye del paquete del servidor en `armar_paquete.sh`.

## 9. Fases
| Fase | Entrega | Cómo se comprueba |
|---|---|---|
| 0 | Maqueta pulsable con datos inventados | **Aprobada el 23-12-2026** |
| 1 | Entrada, sesión de teléfono, menú, elegir unidades y mes, Inicio, buscador, ficha, arreglo del histórico y botón «Ver datos» en el PC | Los tres roles; intentos de abrir páginas del PC rechazados |
| 2 | Plantilla, Resumen, Anexos y Cierres | Cifras iguales a las del PC, con una y con varias unidades |
| 3 | Informes RRHH, documentos del trabajador (contrato, modificación, movimiento e histórico) y descargas con registro | Cifras y archivos iguales; Auditoría apunta cada descarga |
| 4 | Informe Inteligente: abrir, crear, guardar, compartir y descargar | El mismo informe da lo mismo en el PC y en el teléfono |
| 5 | APK, instrucciones de una página y prueba en teléfonos reales | Android de la empresa con VPN; iPhone por navegador |

Las fases 1 a 4 se instalan por la web como cualquier versión y ya se pueden usar en el navegador del teléfono. Cada fase se le
enseña al usuario antes de empezar la siguiente.

## 10. Qué hace falta y qué vigilar
- **Del usuario, en la fase 5:** el certificado público del servidor (no la clave privada) y un Android para probar.
- **En este PC, en la fase 5:** instalar las herramientas de Android. Se pedirá permiso con el tamaño exacto antes de descargar.
- **Arreglo en el PC (fase 1, aprobado):** `historico_trabajador` y `ExportarHistoricoPDFView` (`contratos/views.py`) buscan por número de
  trabajador sin comprobar la unidad. Solo deben abrir el de quien **está o estuvo** en alguna unidad de la cuenta; entonces se ve
  completo, incluidas sus etapas en otras unidades. Quien ve toda la empresa no nota nada.
- **Riesgo aceptado:** los archivos descargados quedan en teléfonos personales. El registro dice quién los bajó, pero no los borra.

## 11. Decisiones propuestas por Claude (se pueden cambiar)
Sin tema oscuro; sin bloqueo de capturas de pantalla, porque ya se permite descargar; lo consultado en el teléfono no suma puntos del
Ranking ni de la Guía; máximo 30 resultados por página; el APK se reparte a mano.
