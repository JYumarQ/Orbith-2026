/**
 * Recorrido "Completa tu primer cierre mensual" (`primer_cierre_declarado`,
 * Administrador y Moderador).
 *
 * - `primer_cierre_declarado:gestor`: en el Gestor de Plantilla, elegir la
 *   unidad → revisar sus datos → "Declarar actualizada" (el logro) → "Volver
 *   a Pendiente". Si el botón está apagado (fuera de plazo, ya declarada o
 *   unidad principal), lo explica y sigue igual. Al final ofrece seguir en
 *   Cierres Mensuales.
 * - `primer_cierre_declarado:cierres`: la pantalla Cierres Mensuales (plazo,
 *   cifras, estados e historial). El botón "Procesar cierres" se quitó el
 *   08-12-2026: Orbith lo hace sola cada día.
 *
 * Lo cargan templates/pages/plantilla/gestor_plantilla.html y
 * templates/pages/cierres/list_cierres.html.
 */
(function () {
  if (!window.OrbithRecorrido) return;

  // Los mismos días que `cierres/constantes.py` (DIA_INICIO_VENTANA / DIA_FIN_VENTANA /
  // DIA_LIMITE_ACTUALIZAR).
  const DIA_INICIO = 20;
  const DIA_FIN = 25;
  const DIA_ACTUALIZAR = 3;

  const enGestor = !!document.getElementById('btn-declarar-unit');
  const enCierres = !!document.getElementById('lista_cierres');

  function iniciar(pasos) {
    window.OrbithRecorrido.iniciar({ pasos: pasos });
  }

  // ------------------------------------------------------------------
  // Gestor de Plantilla
  // ------------------------------------------------------------------
  function unidad() {
    return document.querySelector('#lista-unidades-container .active-unit');
  }

  function botonApagado(id) {
    const b = document.getElementById(id);
    return !b || b.classList.contains('btn-add-disabled');
  }

  // Declaración correcta: el POST de "Declarar actualizada" volvió bien.
  let declarado = false;
  document.body.addEventListener('htmx:afterRequest', function (e) {
    const ruta = (e.detail.pathInfo && e.detail.pathInfo.requestPath) || '';
    if (/\/cierres\/\d+\/declarar\/?$/.test(ruta) && e.detail.successful) declarado = true;
  });

  // Por qué no se puede declarar ahora la unidad elegida.
  function motivoApagado() {
    const u = unidad();
    const dia = new Date().getDate();
    if (u && u.dataset.puedeReabrir === 'true') {
      return 'Esta unidad <strong>ya está declarada</strong> para este mes. Si necesitas corregir algo, usa "Volver a Pendiente" hasta el día ' + DIA_FIN + '.';
    }
    if (dia < DIA_INICIO) {
      return 'Ahora está apagado porque <strong>aún no toca</strong>: se declara desde el día <strong>' + DIA_INICIO +
        '</strong> hasta fin de mes (en plazo hasta el ' + DIA_FIN + '). Vuelve entonces para conseguir el logro.';
    }
    return 'Ahora está apagado: esta unidad no se puede declarar (ya la declaraste este mes, no está entre las tuyas o no tiene cargos).';
  }

  function pasosGestor() {
    const seleccion = window.OrbithPasosSeleccionGestor ? window.OrbithPasosSeleccionGestor().slice(0, 1) : [];
    seleccion.forEach(function (paso) {
      paso.texto = 'Elige la unidad que vas a declarar. Si es una Unidad Principal, despliega sus subunidades con la flecha (o con doble clic) y elige una: ' +
        'las principales no se declaran, su estado sale del de sus subunidades.';
      paso.saltarSi = function () { const u = unidad(); return !!u && u.dataset.esPrincipal !== 'true'; };
    });
    return seleccion.concat([
      {
        selector: '#col-panel-dept, #col-panel-cargo, #col-panel-contrato',
        titulo: 'Revisa antes de declarar',
        texto: 'Al declarar, Orbith guarda una <strong>fotografía</strong> de la unidad tal como está: sus departamentos, cargos y contratos. ' +
          'Esa fotografía es la que leen los informes de ese mes, así que comprueba que todo esté al día. ' +
          'Si a fin de mes no la has declarado, Orbith la cierra sola con lo que haya, y del día 1 al ' + DIA_ACTUALIZAR +
          ' podrás <strong>actualizar</strong> ese cierre automático con este mismo botón.',
      },
      {
        selector: '#btn-declarar-unit', interactivo: true, paciencia: 3000,
        alEntrar: function () { declarado = false; },
        titulo: 'Declarar actualizada',
        texto: function () {
          if (declarado) return '¡Declarada!';
          return botonApagado('btn-declarar-unit')
            ? 'El botón verde del calendario, <strong>"Declarar actualizada"</strong>, cierra el mes de la unidad. ' + motivoApagado()
            : 'Pulsa el botón verde del calendario, <strong>"Declarar actualizada"</strong>, y confirma. ¡Y consigues el logro!';
        },
        textoEspera: 'Pulsa "Declarar actualizada" y confirma.',
        // Apagado, no hay nada que esperar: el paso se puede pasar con "Siguiente".
        esperar: function () {
          if (declarado) return 'declarado';
          return botonApagado('btn-declarar-unit') ? 'apagado' : '';
        },
      },
      {
        selector: '#btn-reabrir-unit, #btn-declarar-unit',
        titulo: 'Si te equivocas',
        texto: function () {
          return (declarado ? '<strong>¡Logro conseguido!</strong> ' : '') +
            'El botón amarillo, <strong>"Volver a Pendiente"</strong>, descarta la fotografía para corregir los datos y volver a declarar, hasta el día ' + DIA_FIN + '. ' +
            'Los cambios que hagas después cuentan para el mes siguiente.';
        },
        acciones: [{
          texto: 'Ver Cierres Mensuales', icono: 'bx-calendar-check',
          ejecutar: function () { window.OrbithRecorrido.continuarEn('/cierres/', 'primer_cierre_declarado:cierres'); },
        }],
      },
    ]);
  }

  // ------------------------------------------------------------------
  // Cierres Mensuales
  // ------------------------------------------------------------------
  function filaDe(selector, id) {
    const el = document.querySelector(selector);
    const fila = el && el.closest('.row');
    if (!fila) return '';
    if (!fila.id) fila.id = id;
    return '#' + fila.id;
  }

  function pasosCierres() {
    return [
      {
        selector: '.inf-hero',
        titulo: 'Cierres Mensuales',
        texto: 'Cada mes, desde el día <strong>' + DIA_INICIO + '</strong> hasta fin de mes, cada unidad declara su plantilla al día ' +
          '(<strong>en plazo</strong> hasta el ' + DIA_FIN + '; después, fuera de plazo). Las que no lo hagan las cierra Orbith sola a fin de mes ' +
          '(<strong>cierre automático</strong>), y se pueden actualizar del día 1 al ' + DIA_ACTUALIZAR + '. Arriba a la derecha ves en qué momento estamos.',
      },
      {
        selector: function () { return filaDe('.inf-kpi', 'orCierresCifras'); },
        titulo: 'Cifras',
        texto: 'Cuántas unidades hay, cuántas están <strong>actualizadas</strong>, cuántas <strong>pendientes</strong> (en plazo, sin declarar) y cuántas <strong>desactualizadas</strong> (pasaron el día ' + DIA_FIN + ' sin declarar).',
      },
      {
        selector: '#search_container, #filter_estado, #lista_cierres',
        titulo: 'Estado por unidad',
        texto: 'Busca una unidad o filtra por estado. El botón de cada fila abre su <strong>historial</strong>: las fotografías de cada mes, ' +
          'marcadas como <strong>En plazo</strong>, <strong>Fuera de plazo</strong> o <strong>Automático</strong>.',
      },
    ];
  }

  window.OrbithRecorridos = window.OrbithRecorridos || {};
  if (enGestor) window.OrbithRecorridos['primer_cierre_declarado:gestor'] = function () { iniciar(pasosGestor()); };
  if (enCierres) window.OrbithRecorridos['primer_cierre_declarado:cierres'] = function () { iniciar(pasosCierres()); };
})();
