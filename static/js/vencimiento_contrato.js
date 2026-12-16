// ==========================================================================
// VENCIMIENTO DEL CONTRATO DETERMINADO (15-12-2026, versión 3.11.1)
//
// · «Vence el 02/04/2027 · quedan 108 días» o «Venció el 03/03/2026 · hace 286
//   días», en Contratación, Editar contrato y Movimiento de nómina. Se calcula en el
//   navegador cada vez: no se guarda, así nunca queda desfasado. «Hoy» lo da el
//   servidor (`data-hoy`), para que sea el día de Cuba y no el del ordenador.
// · En el movimiento de nómina, «Se mantiene / Se renueva»: renovar es una decisión
//   explícita (los días cuentan desde la fecha efectiva). Viene marcada según los
//   cambios —renueva si cambian los días, el tipo, el motivo o el cargo, o si el
//   contrato ya venció— hasta que la persona elige; el servidor aplica la misma
//   regla si no llega ninguna (`contratos.models.renueva_por_defecto`).
//
// Las pantallas llegan por AJAX dentro de ventanas: las escuchas se ponen UNA vez en
// el documento y `iniciar()` se vuelve a llamar cada vez que se carga el archivo.
// ==========================================================================
(function () {
    if (!window.OrbithVencimiento) {
        const DIA = 86400000;

        // Fechas en UTC: sumar días nunca se tuerce por el cambio de hora.
        function aFecha(iso) {
            const p = String(iso || '').split('-');
            if (p.length !== 3) return null;
            const f = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]));
            return isNaN(f.getTime()) ? null : f;
        }
        function sumarDias(fecha, dias) { return new Date(fecha.getTime() + dias * DIA); }
        function dmy(f) {
            return String(f.getUTCDate()).padStart(2, '0') + '/' +
                String(f.getUTCMonth() + 1).padStart(2, '0') + '/' + f.getUTCFullYear();
        }
        function diasEntre(desde, hasta) { return Math.round((hasta - desde) / DIA); }
        function dias(n) { return n + (n === 1 ? ' día' : ' días'); }

        function texto(vence, hoy) {
            const n = diasEntre(hoy, vence);
            if (n > 0) return 'Vence el ' + dmy(vence) + ' · quedan ' + dias(n);
            if (n === 0) return 'Vence hoy, ' + dmy(vence);
            return 'Venció el ' + dmy(vence) + ' · hace ' + dias(-n);
        }

        // Línea fija (`.linea-vencimiento`): el inicio viene en `data-inicio` o se lee
        // del campo de `data-inicio-campo` (Contratación: la fecha de alta que se
        // escribe); los días, de `data-dias` (la situación actual del movimiento) o del
        // campo de duración del mismo formulario.
        function pintarLinea(linea) {
            const form = linea.closest('form');
            const campoInicio = linea.dataset.inicioCampo && form ? form.querySelector(linea.dataset.inicioCampo) : null;
            const inicio = aFecha(campoInicio ? campoInicio.value : linea.dataset.inicio);
            const duracion = form ? form.querySelector('[name="duracion"]') : null;
            const n = parseInt(linea.dataset.dias !== undefined ? linea.dataset.dias
                : (duracion && !duracion.disabled ? duracion.value : ''), 10);
            const hoy = aFecha(linea.dataset.hoy);
            const span = linea.querySelector('.texto-vencimiento') || linea;
            if (!inicio || !hoy || !(n > 0)) {
                linea.hidden = true;
                return;
            }
            const vence = sumarDias(inicio, n);
            span.textContent = texto(vence, hoy);
            linea.classList.toggle('text-danger', diasEntre(hoy, vence) < 0);
            linea.hidden = false;
        }

        // «Se mantiene / Se renueva» del movimiento de nómina.
        function pintarRenovacion(bloque) {
            const form = bloque.closest('form');
            if (!form) return;
            const campo = function (nombre) { return form.querySelector('[name="' + nombre + '"]'); };
            const valor = function (nombre) { const c = campo(nombre); return c ? String(c.value || '') : ''; };
            const duracion = campo('duracion');
            const n = parseInt(duracion && !duracion.disabled ? duracion.value : '', 10);
            const determinado = n > 0;
            bloque.hidden = !determinado;
            if (!determinado) return;   // Indeterminado: no vence, no hay nada que decidir

            const hoy = aFecha(bloque.dataset.hoy);
            const inicio = aFecha(bloque.dataset.inicio);
            const efectiva = aFecha(valor('fecha_efectiva'));
            const mantiene = bloque.querySelector('.texto-mantiene');
            const renueva = bloque.querySelector('.texto-renueva');
            if (mantiene) {
                mantiene.textContent = inicio && hoy
                    ? 'sigue contando desde el ' + dmy(inicio) + '. ' + texto(sumarDias(inicio, n), hoy) + '.'
                    : 'sigue contando desde el período actual.';
            }
            if (renueva) {
                renueva.textContent = efectiva && hoy
                    ? 'los ' + dias(n) + ' cuentan desde la fecha efectiva, ' + dmy(efectiva) + '. ' +
                      texto(sumarDias(efectiva, n), hoy) + '.'
                    : 'los ' + dias(n) + ' cuentan desde la fecha efectiva de este movimiento.';
            }

            if (bloque.dataset.elegido === '1') return;
            const venceActual = aFecha(bloque.dataset.vence);
            const referencia = efectiva || hoy;
            const vencido = !!(venceActual && referencia && referencia >= venceActual);
            const cambia = String(n) !== String(bloque.dataset.duracion || '') ||
                valor('tipo') !== String(bloque.dataset.tipo || '') ||
                valor('motivo') !== String(bloque.dataset.motivo || '') ||
                valor('cargo') !== String(bloque.dataset.cargo || '');
            const marcar = bloque.querySelector('input[name="renovacion"][value="' + (cambia || vencido ? 'renueva' : 'mantiene') + '"]');
            if (marcar) marcar.checked = true;
        }

        function repintar(form) {
            form.querySelectorAll('.linea-vencimiento').forEach(pintarLinea);
            form.querySelectorAll('.bloque-renovacion').forEach(pintarRenovacion);
        }

        // El tipo de contrato enciende o apaga la duración DESPUÉS de consultar al
        // servidor (formulario_contrato.js, movimiento_nomina.html) y no siempre lo
        // avisa con un evento: se vigila el atributo `disabled` para volver a pintar.
        function vigilarDuracion(form) {
            const duracion = form ? form.querySelector('[name="duracion"]') : null;
            if (!duracion || duracion.dataset.vigiladoVencimiento) return;
            duracion.dataset.vigiladoVencimiento = '1';
            new MutationObserver(function () { repintar(form); })
                .observe(duracion, { attributes: true, attributeFilter: ['disabled'] });
        }

        function iniciar() {
            document.querySelectorAll('.linea-vencimiento, .bloque-renovacion').forEach(function (el) {
                vigilarDuracion(el.closest('form'));
            });
            document.querySelectorAll('.linea-vencimiento').forEach(pintarLinea);
            document.querySelectorAll('.bloque-renovacion').forEach(pintarRenovacion);
        }

        function alCambiar(evento) {
            const form = evento.target && evento.target.closest ? evento.target.closest('form') : null;
            if (!form) return;
            if (evento.target.name === 'renovacion') {
                const bloque = evento.target.closest('.bloque-renovacion');
                if (bloque) bloque.dataset.elegido = '1';   // a partir de aquí manda la persona
            }
            repintar(form);
        }
        if (window.jQuery) {
            // Con jQuery llegan también los eventos que lanza el propio Orbith con
            // `.trigger('input')` (no son eventos nativos) y los de Select2.
            window.jQuery(document).on('input change select2:select select2:clear', alCambiar);
        } else {
            document.addEventListener('input', alCambiar);
            document.addEventListener('change', alCambiar);
        }

        window.OrbithVencimiento = { iniciar: iniciar, texto: texto, aFecha: aFecha, sumarDias: sumarDias };
    }
    window.OrbithVencimiento.iniciar();
})();
