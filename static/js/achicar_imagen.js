// ==========================================================================
// FOTOS GRANDES (16-12-2026, versión 3.11.1)
//
// Nginx, en el servidor, rechaza cualquier envío de más de 1 MB (su límite de fábrica)
// y Orbith admitía fotos de hasta 2 MB: una foto de móvil fallaba sin explicación.
// Decisión del usuario: solo las que pasan de ~900 KB se achican en el navegador antes
// de enviarlas —perfil y logo a 1200 px (se ven a 40-200 px), capturas de «Reportar
// problema» a 2000 px y calidad alta, para que el texto se siga leyendo—; las pequeñas
// se envían tal cual. Si aun así no caben, se avisa claro (`demasiadoGrande`).
// ==========================================================================
(function () {
    if (window.OrbithImagen) return;

    const UMBRAL = 900 * 1024;      // a partir de aquí se achica
    const LIMITE = 950 * 1024;      // lo que cabe en un envío (1 MB de Nginx, con margen)
    const TIPOS = ['image/jpeg', 'image/png', 'image/webp'];

    function cargar(fichero) {
        return new Promise(function (resolver, rechazar) {
            const url = URL.createObjectURL(fichero);
            const img = new Image();
            img.onload = function () { URL.revokeObjectURL(url); resolver(img); };
            img.onerror = function () { URL.revokeObjectURL(url); rechazar(new Error('imagen')); };
            img.src = url;
        });
    }

    function aBlob(lienzo, tipo, calidad) {
        return new Promise(function (resolver) { lienzo.toBlob(resolver, tipo, calidad); });
    }

    // Devuelve una promesa con el fichero listo para enviar: el mismo si es pequeño o no
    // es una imagen que se pueda redibujar; si no, uno nuevo más pequeño. Si al primer
    // intento aún no cabe en un envío, baja un poco la calidad y, si hace falta, el
    // tamaño (una foto de móvil adjunta a un reporte), hasta que quepa.
    async function achicar(fichero, ladoMaximo, calidad) {
        if (!fichero || fichero.size <= UMBRAL || TIPOS.indexOf(fichero.type) === -1) return fichero;
        let img;
        try { img = await cargar(fichero); } catch (e) { return fichero; }
        const intentos = [[1, calidad], [1, 0.8], [1, 0.7], [0.8, 0.7], [0.65, 0.7]];
        let mejor = null, tipoMejor = 'image/jpeg';
        for (const [factor, q] of intentos) {
            const lado = ladoMaximo * factor;
            const escala = Math.min(1, lado / Math.max(img.naturalWidth, img.naturalHeight));
            const lienzo = document.createElement('canvas');
            lienzo.width = Math.max(1, Math.round(img.naturalWidth * escala));
            lienzo.height = Math.max(1, Math.round(img.naturalHeight * escala));
            const ctx = lienzo.getContext('2d');
            // PNG conserva la transparencia (logos) mientras quepa; si no, JPEG.
            let tipo = fichero.type === 'image/png' && !mejor ? 'image/png' : 'image/jpeg';
            if (tipo === 'image/jpeg') { ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, lienzo.width, lienzo.height); }
            ctx.drawImage(img, 0, 0, lienzo.width, lienzo.height);
            let blob = await aBlob(lienzo, tipo, q);
            if (blob && blob.size > LIMITE && tipo === 'image/png') {
                tipo = 'image/jpeg';
                ctx.globalCompositeOperation = 'destination-over';
                ctx.fillStyle = '#fff';
                ctx.fillRect(0, 0, lienzo.width, lienzo.height);
                blob = await aBlob(lienzo, tipo, q);
            }
            if (blob && (!mejor || blob.size < mejor.size)) { mejor = blob; tipoMejor = tipo; }
            if (mejor && mejor.size <= LIMITE) break;
        }
        if (!mejor || mejor.size >= fichero.size) return fichero;
        const nombre = fichero.name.replace(/\.[^.]+$/, '') + (tipoMejor === 'image/png' ? '.png' : '.jpg');
        return new File([mejor], nombre, { type: tipoMejor, lastModified: Date.now() });
    }

    function megas(octetos) { return (octetos / (1024 * 1024)).toFixed(1).replace('.', ','); }

    // ¿El envío pasaría del límite? Devuelve el texto del aviso o '' si cabe.
    function demasiadoGrande(ficheros) {
        const total = (ficheros || []).reduce(function (s, f) { return s + (f ? f.size : 0); }, 0);
        if (total <= LIMITE) return '';
        return 'Lo que va a enviar ocupa ' + megas(total) + ' MB y el servidor solo acepta hasta 1 MB por envío. ' +
            (ficheros.length > 1 ? 'Quite alguna imagen o envíelas en varios reportes.' : 'Use una imagen más pequeña.');
    }

    // Texto para la respuesta 413 de Nginx («demasiado grande»), por si llegara igual.
    const MENSAJE_413 = 'La imagen supera el límite del servidor (1 MB por envío). Use una imagen más pequeña.';

    window.OrbithImagen = { achicar: achicar, demasiadoGrande: demasiadoGrande, MENSAJE_413: MENSAJE_413 };
})();
