/* Orbith en el teléfono: capas (menú y hojas), volver atrás y ver la contraseña. */
(function () {
  'use strict';
  var pagina = document.getElementById('pagina');
  var abierta = null;   // capa que se ve
  var foco = null;      // a dónde vuelve el foco al cerrarla
  var despues = null;   // qué hacer cuando ya se ha cerrado
  var cerrando = false; // ya se ha pedido cerrar: un segundo toque se ignora

  /* Abrir una capa añade un paso al historial: así el botón Atrás del teléfono la
     cierra en vez de salir de la pantalla. */
  function abre(id) {
    abierta = document.getElementById(id);
    foco = document.activeElement;
    abierta.hidden = false;
    pagina.inert = true;
    document.body.style.overflow = 'hidden';
    history.pushState({ capa: id }, '');
    var primero = abierta.querySelector('a, button');
    if (primero) primero.focus({ preventScroll: true });
    abierta.dispatchEvent(new CustomEvent('capa:abierta'));
  }

  function cierra(luego) {
    if (!abierta || cerrando) return;
    cerrando = true;
    despues = luego || null;
    history.back();
  }

  addEventListener('popstate', function () {
    cerrando = false;
    if (!abierta) return;
    abierta.hidden = true;
    abierta = null;
    pagina.inert = false;
    document.body.style.overflow = '';
    if (foco) foco.focus({ preventScroll: true });
    var luego = despues;
    despues = null;
    if (luego) luego();
  });

  addEventListener('keydown', function (e) { if (e.key === 'Escape') cierra(); });

  document.addEventListener('click', function (e) {
    var boton = e.target.closest('[data-abre]');
    if (boton) return abre(boton.dataset.abre);
    if (e.target.closest('[data-cierra]')) return cierra();

    // Un enlace del menú: primero se quita el paso de la capa y después se navega.
    var enlace = e.target.closest('.capa a[href]');
    if (enlace) {
      e.preventDefault();
      return cierra(function () {
        // Un archivo se baja sin salir de la pantalla: algo tiene que decir que está en marcha.
        if (enlace.hasAttribute('data-baja')) dice('Preparando el archivo…');
        location.assign(enlace.href);
      });
    }

    var atras = e.target.closest('[data-atras]');
    if (atras && vieneDeOtraPantalla()) {
      e.preventDefault();
      return history.back();
    }

    var ver = e.target.closest('[data-ver-clave]');
    if (ver) {
      var campo = document.getElementById(ver.dataset.verClave);
      var seVe = campo.type === 'password';
      campo.type = seVe ? 'text' : 'password';
      ver.setAttribute('aria-pressed', seVe);
      ver.setAttribute('aria-label', seVe ? 'Ocultar la contraseña' : 'Ver la contraseña');
    }
  });

  /* Un aviso corto que se quita solo. */
  function dice(texto) {
    var aviso = document.createElement('div');
    aviso.className = 'toast';
    aviso.setAttribute('role', 'status');
    aviso.textContent = texto;
    document.body.appendChild(aviso);
    setTimeout(function () { aviso.remove(); }, 4000);
  }

  /* Lo que solo hace falta con cierta opción marcada: `data-si="campo=valor"`. */
  document.querySelectorAll('[data-si]').forEach(function (bloque) {
    var regla = bloque.dataset.si.split('=');
    var opciones = bloque.closest('form').querySelectorAll('[name="' + regla[0] + '"]');
    function mira() {
      bloque.hidden = ![].some.call(opciones, function (o) { return o.checked && o.value === regla[1]; });
    }
    opciones.forEach(function (o) { o.addEventListener('change', mira); });
    mira();
  });

  /* El buscador. Se envía sin salir de la página y luego se abren los resultados: así una
     segunda búsqueda no deja otro paso en el historial. */
  document.addEventListener('submit', function (e) {
    var formulario = e.target.closest('[data-envia]');
    if (!formulario) return;
    e.preventDefault();
    fetch(formulario.action, { method: 'POST', body: new FormData(formulario), redirect: 'manual' })
      .then(function (respuesta) {
        // Guardado = redirección. Si no, se envía de la forma normal y se ve el aviso.
        if (respuesta.type !== 'opaqueredirect') { formulario.submit(); return; }
        if (location.pathname === new URL(formulario.action).pathname) location.replace(formulario.action);
        else location.assign(formulario.action);
      }, function () { formulario.submit(); });
  });

  /* Una hoja que solo cambia la dirección (el mes de Altas y Bajas): primero se cierra. */
  document.addEventListener('submit', function (e) {
    var formulario = e.target.closest('[data-ir]');
    if (!formulario) return;
    e.preventDefault();
    var destino = location.pathname + '?' + new URLSearchParams(new FormData(formulario));
    cierra(function () { location.assign(destino); });
  });

  /* Volver a la pantalla anterior solo si era de la app; si no, el enlace va al Inicio. */
  function vieneDeOtraPantalla() {
    var antes = document.referrer;
    return history.length > 1 && antes.indexOf(location.origin + '/movil/') === 0 &&
      antes.indexOf('/movil/entrar/') < 0;
  }

  /* Órbita del Inicio: tocar un planeta pone su unidad en el centro, y volver a tocarlo
     devuelve el total. Los datos ya vienen en la página. */
  function ponPlaneta(planeta) {
    var dato = {};
    ['arco', 'orbita-porciento', 'orbita-plazas', 'orbita-nombre', 'orbita-guia'].forEach(function (id) {
      dato[id] = document.getElementById(id);
    });
    var arco = dato.arco;
    if (!arco.dataset.total) {
      arco.dataset.total = JSON.stringify([arco.getAttribute('stroke-dasharray'),
        dato['orbita-porciento'].textContent, dato['orbita-plazas'].textContent]);
    }
    var elegido = planeta.classList.contains('on') ? null : planeta;
    document.querySelectorAll('.planeta').forEach(function (p) {
      p.classList.toggle('on', p === elegido);
      p.setAttribute('aria-pressed', p === elegido);
    });
    var total = JSON.parse(arco.dataset.total);
    var ver = elegido ? [elegido.dataset.arco, elegido.dataset.porciento, elegido.dataset.plazas] : total;
    arco.setAttribute('stroke-dasharray', ver[0]);
    arco.setAttribute('stroke', elegido ? elegido.dataset.color : '#a5b4fc');
    arco.setAttribute('opacity', ver[1] === '0 %' ? 0 : 1);
    dato['orbita-porciento'].textContent = ver[1];
    dato['orbita-plazas'].textContent = ver[2];
    if (elegido) {
      dato['orbita-nombre'].firstElementChild.textContent = elegido.dataset.nombre;
      dato['orbita-nombre'].href = elegido.dataset.enlace;
    }
    dato['orbita-nombre'].hidden = !elegido;
    dato['orbita-guia'].hidden = !!elegido;
  }
  document.addEventListener('click', function (e) {
    var planeta = e.target.closest('.planeta');
    if (planeta) ponPlaneta(planeta);
  });
  document.addEventListener('keydown', function (e) {
    var planeta = e.target.closest && e.target.closest('.planeta');
    if (planeta && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); ponPlaneta(planeta); }
  });

  /* Hojas de unidades y de mes. Se guarda sin salir de la página y se recarga: así Atrás no
     vuelve a pasar por la misma pantalla. Si falla la conexión, se envía de la forma normal. */
  document.addEventListener('submit', function (e) {
    var formulario = e.target.closest('[data-recarga]');
    if (!formulario) return;
    e.preventDefault();
    var datos = new FormData(formulario);
    var boton = e.submitter;
    if (boton && boton.name) datos.append(boton.name, boton.value);
    cierra(function () {
      fetch(formulario.action, { method: 'POST', body: datos, redirect: 'manual' })
        .then(function () { location.reload(); }, function () {
          // `submit()` no envía el botón pulsado: se añade como un campo más.
          if (boton && boton.name) {
            var campo = document.createElement('input');
            campo.type = 'hidden'; campo.name = boton.name; campo.value = boton.value;
            formulario.appendChild(campo);
          }
          formulario.submit();
        });
    });
  });

  /* Hoja de unidades. */
  var hoja = document.getElementById('hoja-unidades');
  if (hoja) preparaUnidades();

  function norma(texto) {
    return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
  }

  function preparaUnidades() {
    var formulario = hoja.querySelector('form');
    var marcas = [].slice.call(hoja.querySelectorAll('.marca'));
    var elegidas = document.getElementById('elegidas');
    var buscador = document.getElementById('busca-unidad');
    var iniciales = marcas.map(function (m) { return casilla(m).checked; });

    function casilla(marca) { return marca.querySelector('input'); }

    function pinta() {
      var puestas = marcas.filter(function (m) { return casilla(m).checked; });
      var numeros = puestas.map(function (m) { return m.dataset.pk; });
      marcas.forEach(function (m) {
        var hijas = marcas.filter(function (h) { return h.dataset.padre === m.dataset.pk; }).length;
        var dentro = !casilla(m).checked && numeros.indexOf(m.dataset.padre) >= 0;
        m.classList.toggle('dentro', dentro);
        m.querySelector('.sub').textContent = dentro ? 'Incluida en ' + m.dataset.nombrePadre
          : hijas === 1 ? 'Incluye su subunidad' : hijas ? 'Incluye sus ' + hijas + ' subunidades' : '';
      });
      elegidas.textContent = puestas.length ? '' : 'Sin marcar ninguna, se ven todas.';
      puestas.forEach(function (m) {
        ficha(m.dataset.nombre, 'Quitar ' + m.dataset.nombre, function () { casilla(m).checked = false; });
      });
      if (puestas.length > 1) {
        ficha('Quitar todas', '', function () { puestas.forEach(function (m) { casilla(m).checked = false; }); });
      }
      document.getElementById('aplicar-unidades').textContent =
        puestas.length ? 'Aplicar (' + puestas.length + ')' : 'Ver todas';
    }

    function ficha(texto, rotulo, alTocar) {
      var boton = document.createElement('button');
      boton.type = 'button';
      if (rotulo) {
        boton.setAttribute('aria-label', rotulo);
        boton.innerHTML = '<span></span><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
        boton.firstChild.textContent = texto;
      } else {
        boton.className = 'sin-fondo';
        boton.textContent = texto;
      }
      boton.addEventListener('click', function () { alTocar(); pinta(); });
      elegidas.appendChild(boton);
    }

    buscador.addEventListener('input', function () {
      var texto = norma(buscador.value);
      var hay = 0;
      marcas.forEach(function (m) {
        var esta = norma(m.dataset.nombre + ' ' + (m.dataset.nombrePadre || '')).indexOf(texto) >= 0;
        m.hidden = !esta;
        hay += esta;
      });
      document.getElementById('sin-unidad').hidden = hay > 0;
    });
    // La tecla «Ir» del teclado cierra el teclado; no aplica todavía.
    buscador.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); buscador.blur(); }
    });
    hoja.addEventListener('change', pinta);
    // Al abrir de nuevo se ve lo aplicado, no lo que se dejó a medias con «Cancelar».
    hoja.addEventListener('capa:abierta', function () {
      marcas.forEach(function (m, i) { casilla(m).checked = iniciales[i]; m.hidden = false; });
      buscador.value = '';
      document.getElementById('sin-unidad').hidden = true;
      pinta();
    });

    pinta();
  }
})();
