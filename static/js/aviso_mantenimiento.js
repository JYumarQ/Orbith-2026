// ==========================================================================
// AVISO DE MANTENIMIENTO (16-12-2026, versión 3.12.0)
//
// Cuando el Administrador avisa del mantenimiento, a todos les sale esta ventana
// encima de todo: NO se puede cerrar, SÍ se puede arrastrar (por si tapa algo que la
// persona estaba haciendo) y lleva la cuenta atrás hasta la hora de entrada.
//
// Llega sin preguntar nunca al servidor aparte (decisión del usuario, por la carga):
//   · al cargar o cambiar de página: <div id="orbithAvisoMantenimiento"> de base.html;
//   · en la respuesta de lo que la persona ya hace (guardar, abrir una ventana,
//     filtrar…): la cabecera X-Orbith-Mantenimiento que pone el middleware.
// Quien no haga nada no la ve. A cero, al usuario se le recarga la página y el
// servidor lo lleva a la entrada con el mensaje de mantenimiento; al Administrador
// (no sale de Orbith) se le avisa y la ventana se va sola.
// ==========================================================================
(function () {
    if (window.OrbithMantenimiento) return;

    const CABECERA = 'X-Orbith-Mantenimiento';
    const CLAVE_POSICION = 'orbith_aviso_mantenimiento_posicion';
    let ventana = null, fin = 0, hora = '', reloj = null, esAdmin = false, llegado = false;

    function guardarPosicion() {
        try {
            sessionStorage.setItem(CLAVE_POSICION, JSON.stringify({ x: ventana.offsetLeft, y: ventana.offsetTop }));
        } catch (e) { /* sin almacenamiento: vuelve a su sitio en cada página */ }
    }

    function colocar(x, y) {
        const maxX = Math.max(0, window.innerWidth - ventana.offsetWidth - 8);
        const maxY = Math.max(0, window.innerHeight - ventana.offsetHeight - 8);
        ventana.style.left = Math.min(Math.max(8, x), maxX) + 'px';
        ventana.style.top = Math.min(Math.max(8, y), maxY) + 'px';
    }

    function hacerArrastrable() {
        let dx = 0, dy = 0, moviendo = false;
        ventana.addEventListener('pointerdown', function (e) {
            moviendo = true;
            dx = e.clientX - ventana.offsetLeft;
            dy = e.clientY - ventana.offsetTop;
            ventana.setPointerCapture(e.pointerId);
            ventana.style.cursor = 'grabbing';
        });
        ventana.addEventListener('pointermove', function (e) {
            if (moviendo) colocar(e.clientX - dx, e.clientY - dy);
        });
        ventana.addEventListener('pointerup', function () {
            moviendo = false;
            ventana.style.cursor = 'grab';
            guardarPosicion();
        });
        window.addEventListener('resize', function () {
            if (ventana) colocar(ventana.offsetLeft, ventana.offsetTop);
        });
    }

    function crear() {
        ventana = document.createElement('div');
        ventana.id = 'ventanaAvisoMantenimiento';
        ventana.setAttribute('role', 'alertdialog');
        ventana.setAttribute('aria-live', 'assertive');
        ventana.setAttribute('aria-label', 'Aviso de mantenimiento');
        ventana.style.cssText = 'position:fixed;z-index:20000;width:320px;max-width:calc(100vw - 16px);' +
            'background:var(--bs-body-bg,#fff);color:var(--bs-body-color,#566a7f);' +
            'border:2px solid var(--bs-danger,#ff3e1d);border-radius:12px;' +
            'box-shadow:0 8px 24px rgba(0,0,0,.25);cursor:grab;user-select:none;touch-action:none;';
        ventana.innerHTML =
            '<div style="display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:10px 10px 0 0;' +
            'background:rgba(255,62,29,.12);color:var(--bs-danger,#ff3e1d);font-weight:600;font-size:.9rem">' +
            '<i class="bx bx-move" aria-hidden="true"></i><span>Orbith entrará en mantenimiento</span></div>' +
            '<div style="padding:10px 14px 12px">' +
            '<div data-cuenta style="font-size:2rem;font-weight:600;line-height:1.2;color:var(--bs-danger,#ff3e1d);' +
            'font-variant-numeric:tabular-nums">5:00</div>' +
            '<div data-texto style="font-size:.85rem;margin-top:4px"></div>' +
            '<div style="font-size:.72rem;opacity:.75;margin-top:6px">No se puede cerrar · arrástrela si le tapa algo</div>' +
            '</div>';
        document.body.appendChild(ventana);
        let posicion = null;
        try { posicion = JSON.parse(sessionStorage.getItem(CLAVE_POSICION) || 'null'); } catch (e) { posicion = null; }
        if (posicion) colocar(posicion.x, posicion.y);
        // Abajo a la derecha: arriba taparía las barras de botones de las páginas.
        else colocar(window.innerWidth - ventana.offsetWidth - 24, window.innerHeight - ventana.offsetHeight - 24);
        hacerArrastrable();
    }

    function texto(t) { ventana.querySelector('[data-texto]').textContent = t; }

    function pintar() {
        const s = Math.max(0, Math.round((fin - Date.now()) / 1000));
        ventana.querySelector('[data-cuenta]').textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
        if (s === 0) alLlegar();
    }

    function alLlegar() {
        clearInterval(reloj);
        llegado = true;
        if (esAdmin) {
            texto('Orbith ya está en mantenimiento: los usuarios no pueden entrar. Se reabre desde Administración › Usuarios.');
            setTimeout(ocultar, 15000);
        } else {
            texto('Orbith está entrando en mantenimiento…');
            setTimeout(function () { window.location.reload(); }, 3000);
        }
    }

    function mostrar(segundos, horaDeEntrada) {
        if (!(segundos >= 0)) return;
        if (!ventana) crear();
        llegado = false;
        fin = Date.now() + segundos * 1000;
        hora = horaDeEntrada || '';
        texto(esAdmin
            ? 'A las ' + hora + ' los usuarios saldrán de Orbith. Los Administradores pueden seguir.'
            : 'Guarde lo que esté haciendo. A las ' + hora + ' se cerrará su sesión.');
        // Con el texto ya puesto se sabe su altura: que quede entera dentro de la pantalla.
        colocar(ventana.offsetLeft, ventana.offsetTop);
        clearInterval(reloj);
        reloj = setInterval(pintar, 1000);
        pintar();
    }

    function ocultar() {
        clearInterval(reloj);
        if (ventana) ventana.remove();
        ventana = null;
    }

    // «<segundos>;<HH:MM>» o «ninguno» (el Administrador canceló el aviso).
    function leer(valor) {
        if (!valor) return;
        if (valor === 'ninguno') {
            if (ventana && !llegado) ocultar();
            return;
        }
        const partes = valor.split(';');
        mostrar(parseInt(partes[0], 10), partes[1]);
    }

    // --- Las respuestas que la página ya recibe ---
    if (window.jQuery) {
        jQuery(document).ajaxComplete(function (e, xhr) {
            try { leer(xhr.getResponseHeader(CABECERA)); } catch (err) { /* nada */ }
        });
    }
    document.addEventListener('htmx:afterRequest', function (e) {
        const xhr = e.detail && e.detail.xhr;
        try { if (xhr) leer(xhr.getResponseHeader(CABECERA)); } catch (err) { /* nada */ }
    });
    if (window.fetch) {
        const fetchOriginal = window.fetch;
        window.fetch = function () {
            return fetchOriginal.apply(this, arguments).then(function (respuesta) {
                try { leer(respuesta.headers.get(CABECERA)); } catch (err) { /* nada */ }
                return respuesta;
            });
        };
    }

    // --- Al cargar la página ---
    function alCargar() {
        const datos = document.getElementById('orbithAvisoMantenimiento');
        if (!datos) return;
        esAdmin = datos.dataset.admin === '1';
        if (datos.dataset.segundos) mostrar(parseInt(datos.dataset.segundos, 10), datos.dataset.hora);
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', alCargar);
    else alCargar();

    window.OrbithMantenimiento = { mostrar: mostrar, ocultar: ocultar, leer: leer };
})();
