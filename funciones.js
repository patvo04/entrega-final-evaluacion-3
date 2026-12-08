const routes = {
    '': CatalogoPage,
    '#/': CatalogoPage,
    '#/login': LoginPage,
    '#/registro': RegistroPage,
    '#/mis-pedidos': MisPedidosPage,
    '#/admin': AdminPage
};

window.irAlCatalogo = function(event) {
    event.preventDefault();
    document.getElementById('catalogo')?.scrollIntoView({behavior: 'smooth', block: 'start'});
};

function iniciarContador() {
    try {
        if (window.intervaloContador) clearInterval(window.intervaloContador);

        const elementoDias = document.getElementById('dias');
        if (!elementoDias) return;

        const fechaLimite = new Date("Dec 31, 2026 23:59:59").getTime();

        window.intervaloContador = setInterval(function() {
            const ahora = new Date().getTime();
            const distancia = fechaLimite - ahora;

            if (distancia < 0) {
                clearInterval(window.intervaloContador);
                if(document.getElementById('dias')) document.getElementById('dias').innerText = "00";
                if(document.getElementById('horas')) document.getElementById('horas').innerText = "00";
                if(document.getElementById('min')) document.getElementById('min').innerText = "00";
                if(document.getElementById('seg')) document.getElementById('seg').innerText = "00";
                return;
            }

            const dias = Math.floor(distancia / (1000 * 60 * 60 * 24));
            const horas = Math.floor((distancia % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60));
            const minutos = Math.floor((distancia % (1000 * 60 * 60)) / (1000 * 60));
            const segundos = Math.floor((distancia % (1000 * 60)) / 1000);

            if(document.getElementById('dias')) document.getElementById('dias').innerText = dias.toString().padStart(2, '0');
            if(document.getElementById('horas')) document.getElementById('horas').innerText = horas.toString().padStart(2, '0');
            if(document.getElementById('min')) document.getElementById('min').innerText = minutos.toString().padStart(2, '0');
            if(document.getElementById('seg')) document.getElementById('seg').innerText = segundos.toString().padStart(2, '0');
        }, 1000); 
    } catch (error) {
        console.error("Error en el contador:", error);
    }
}

const GATEWAY_URL = window.EME_GATEWAY_URL || window.location.origin;
const leerLista = (key) => {
    try { const value = JSON.parse(localStorage.getItem(key) || '[]'); return Array.isArray(value) ? value : []; }
    catch { return []; }
};
const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
window.productosCatalogo = new Map();
window.catalogoOffset = 0;
for (const key of ['bearer_token', 'user_info', 'esAdmin']) localStorage.removeItem(key);
const apiFetch = async (url, options = {}) => {
    const response = await fetch(url, { ...options, signal: options.signal ?? AbortSignal.timeout(15000) });
    if (response.status === 401 && !url.endsWith('/login')) {
        sessionStorage.removeItem('bearer_token');
        sessionStorage.removeItem('user_info');
        sessionStorage.removeItem('esAdmin');
        window.location.hash = '#/login';
    }
    return response;
};
window.carrito = leerLista('carrito_eme').filter(i => Number.isSafeInteger(i.product_id) && i.product_id > 0 && Number.isSafeInteger(i.quantity) && i.quantity > 0 && Number.isSafeInteger(i.price));
window.wishlist = leerLista('wishlist_eme').filter(i => Number.isSafeInteger(i.id) && i.id > 0);

// 1. FUNCIONES DE DRAWERS LATERALES 
window.abrirCarrito = function() {
    document.getElementById('cartDrawer')?.classList.add('open');
    document.getElementById('cartOverlay')?.classList.add('open');
    window.renderizarDrawers();
};

window.cerrarCarrito = function() {
    document.getElementById('cartDrawer')?.classList.remove('open');
    document.getElementById('cartOverlay')?.classList.remove('open');
};

window.abrirListaDeseos = function() {
    document.getElementById('wishlistDrawer')?.classList.add('open');
    window.renderizarDeseos();
    document.getElementById('wishlistOverlay')?.classList.add('open');
};

window.cerrarListaDeseos = function() {
    document.getElementById('wishlistDrawer')?.classList.remove('open');
    document.getElementById('wishlistOverlay')?.classList.remove('open');
};

window.eliminarDelCarrito = function(productId) {
    window.carrito = window.carrito.filter(i => i.product_id !== productId);
    localStorage.setItem('carrito_eme', JSON.stringify(window.carrito));
    window.renderizarDrawers();
};

window.renderizarDrawers = function() {
    const cartItemsContainer = document.getElementById('cart-items-container');
    const cartEmptyState = document.getElementById('cart-empty-state');
    const cartCheckoutFooter = document.getElementById('cart-checkout-footer');
    const cartTotalElement = document.getElementById('cart-total');
    const cartCountBadge = document.getElementById('cart-count');

    const totalUnidades = window.carrito.reduce((acc, item) => acc + item.quantity, 0);
    if (cartCountBadge) cartCountBadge.innerText = totalUnidades;
    const headerBadge = document.getElementById('header-cart-count');
    if (headerBadge) headerBadge.textContent = totalUnidades ? ` (${totalUnidades})` : '';

    if (!cartItemsContainer) return;

    if (window.carrito.length === 0) {
        cartItemsContainer.innerHTML = "";
        if (cartEmptyState) cartEmptyState.style.display = "block";
        if (cartCheckoutFooter) cartCheckoutFooter.style.display = "none";
    } else {
        if (cartEmptyState) cartEmptyState.style.display = "none";
        if (cartCheckoutFooter) cartCheckoutFooter.style.display = "block";

        cartItemsContainer.innerHTML = window.carrito.map(item => `
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; border-bottom:1px solid #eee; padding-bottom:8px;">
                <div>
                    <strong>${escapeHTML(item.name)}</strong><br>
                    <small>Cantidad: ${item.quantity} x $${item.price.toLocaleString('es-CL')}</small>
                </div>
                <button onclick="eliminarDelCarrito(${item.product_id})" style="background:none; border:none; color:#c00; cursor:pointer; font-size:16px;">✕</button>
            </div>
        `).join('');

        if (cartTotalElement) {
            const totalReferencial = window.carrito.reduce((acc, item) => acc + (item.price * item.quantity), 0);
            cartTotalElement.innerText = `$${totalReferencial.toLocaleString('es-CL')}`;
        }
    }
};

// 2. ENRUTADOR PRINCIPAL
const router = () => {
    const path = window.location.hash;
    const pageToRender = routes[path] || CatalogoPage;
    document.body.classList.toggle('is-inner', pageToRender !== CatalogoPage);

    document.getElementById('app-root').innerHTML = pageToRender();
    window.scrollTo({top: 0, behavior: 'instant'});

    if (typeof iniciarContador === 'function') {
        iniciarContador();
    }

    const adminItem = document.getElementById('admin-nav-item');
    if (adminItem) {
        adminItem.style.display = sessionStorage.getItem('esAdmin') === 'true' ? 'inline-block' : 'none';
    }

    if (path === '' || path === '#/') {
        window.cargarCatalogoSeguro();
    } else if (path === '#/admin') {
        window.cargarAdministracion();
    } else if (path === '#/mis-pedidos') {
        window.cargarMisPedidosGraphQL();
    }
};

window.addEventListener('hashchange', router);
window.addEventListener('DOMContentLoaded', () => {
    if (typeof HeaderComponent === 'function' && document.getElementById('header-root')) {
        document.getElementById('header-root').innerHTML = HeaderComponent();
    }
    if (typeof FooterComponent === 'function' && document.getElementById('footer-root')) {
        document.getElementById('footer-root').innerHTML = FooterComponent();
    }
    router();
    window.renderizarDrawers();
});

// 3. AUTENTICACIÓN Y REGISTRO (Hacia Auth Service y Clients Service)
window.validarLogin = async function(event) {
    event.preventDefault();
    const email = event.target.querySelector('input[type="email"]').value;
    const password = event.target.querySelector('input[type="password"]').value;

    try {
        const resp = await apiFetch(`${GATEWAY_URL}/api/v1/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, password })
        });
        const data = await resp.json();
        if (!resp.ok) {
            alert(`${data.detail || "Credenciales inválidas"}`);
            return;
        }
        sessionStorage.setItem('bearer_token', data.token);
        sessionStorage.setItem('user_info', JSON.stringify(data.user));
        sessionStorage.setItem('esAdmin', data.user.role === 'admin' ? 'true' : 'false');
        alert(`Bienvenido, ${data.user.full_name}`);
        window.location.hash = "#/";
    } catch (err) {
        console.error("Error de conexión con el API Gateway:", err);
    }
};

window.registrarUsuario = async function(event) {
    event.preventDefault();
    const form = event.target;
    const payload = {
        full_name: form.querySelector('[name="full_name"]').value,
        run: form.querySelector('[name="run"]').value,
        address: form.querySelector('[name="address"]').value,
        email: form.querySelector('[name="email"]').value,
        password: form.querySelector('[name="password"]').value
    };

    try {
        const resp = await apiFetch(`${GATEWAY_URL}/api/v1/register`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const data = await resp.json();
        if (resp.ok) {
            alert("Cuenta creada correctamente. Ahora puedes iniciar sesión.");
            window.location.hash = "#/login";
        } else {
            alert(`Error: ${data.detail}`);
        }
    } catch (err) {
        console.error("Error al registrar:", err);
    }
};

window.cerrarSesion = async function() {
    const token = sessionStorage.getItem('bearer_token');
    try {
        const resp = await apiFetch(`${GATEWAY_URL}/api/v1/logout`, {method: 'POST', headers: {Authorization: `Bearer ${token}`}});
        if (!resp.ok && resp.status !== 401) throw new Error('No fue posible revocar la sesión. Reintenta.');
    } catch (error) { alert(error.message); return; }
    sessionStorage.removeItem('bearer_token');
    sessionStorage.removeItem('user_info');
    sessionStorage.removeItem('esAdmin');
    window.location.hash = "#/login";
};

// 4. CATÁLOGO, CARRITO Y ADMIN (Hacia Inventory Service)
window.cargarCatalogoSeguro = async function(offset = 0) {
    window.catalogoOffset = offset;
    try {
        const resp = await apiFetch(`${GATEWAY_URL}/api/v1/products?available=true&limit=12&offset=${offset}`);
        const data = await resp.json();
        const contenedor = document.getElementById('catalogo-grid');
        if (!contenedor) return;
        if (!resp.ok || !data.products) { contenedor.innerHTML = '<p class="catalog-message" role="alert">No pudimos cargar la colección. <button onclick="cargarCatalogoSeguro()">Reintentar</button></p>'; return; }
        if (!data.products.length) { contenedor.innerHTML = '<p class="catalog-message">Pronto tendremos nuevas prendas disponibles.</p>'; return; }
        data.products.forEach(p => window.productosCatalogo.set(p.id, p));

        contenedor.innerHTML = data.products.map(p => `
            <article class="product-card">
                <div class="product-visual">
                    <img src="/${escapeHTML(p.image)}" alt="${escapeHTML(p.name)}" loading="lazy" width="600" height="720" onerror="this.onerror=null;this.src='/imagenes/Vintage%20graphic%20tee.jpg'">
                    <span class="product-label">${p.stock > 0 ? 'NUEVA COLECCIÓN' : 'AGOTADO'}</span>
                    <button class="product-wish" onclick="guardarDeseo(${p.id})" aria-label="GUARDAR ${escapeHTML(p.name)}" title="Guardar en deseos">♡</button>
                </div>
                <div class="product-info">
                    <span class="badge-cat">${escapeHTML(p.category)}</span>
                    <h3>${escapeHTML(p.name)}</h3>
                    <p class="price">$${p.price.toLocaleString('es-CL')}</p>
                    <small>Stock disponible: ${p.stock}</small>
                    <button class="btn-dark" ${p.stock <= 0 ? 'disabled' : ''} 
                        onclick="agregarProductoCatalogo(${p.id})">
                        ${p.stock > 0 ? 'AGREGAR AL CARRITO' : 'AGOTADO'}
                    </button>
                </div>
            </article>
        `).join('');
        contenedor.insertAdjacentHTML('beforeend', `<div class="pagination">
            ${offset > 0 ? `<button onclick="cargarCatalogoSeguro(${Math.max(0, offset-12)})">Anterior</button>` : ''}
            ${offset+12 < data.total ? `<button onclick="cargarCatalogoSeguro(${offset+12})">Siguiente</button>` : ''}
        </div>`);
    } catch (err) {
        console.error("Error cargando catálogo:", err);
        const contenedor = document.getElementById('catalogo-grid');
        if (contenedor) contenedor.innerHTML = '<p class="catalog-message" role="alert">No hay conexión con la tienda. <button onclick="cargarCatalogoSeguro()">Reintentar</button></p>';
    }
};

window.agregarProductoCatalogo = function(id) {
    const product = window.productosCatalogo.get(id);
    if (product) window.agregarAlCarrito(product.id, product.name, product.price);
};
window.agregarAlCarrito = function(id, name, price) {
    const item = window.carrito.find(i => i.product_id === id);
    if (item) {
        item.quantity += 1;
    } else {
        window.carrito.push({ product_id: id, name, price, quantity: 1 });
    }
    localStorage.setItem('carrito_eme', JSON.stringify(window.carrito));
    window.renderizarDrawers();
    alert(`🛒 ${name} añadido al carrito.`);
};

window.crearProductoAdmin = async function(event) {
    event.preventDefault();
    const token = sessionStorage.getItem('bearer_token');
    const form = event.target;
    const payload = {
        name: form.querySelector('[name="name"]').value,
        category: form.querySelector('[name="category"]').value,
        price: parseInt(form.querySelector('[name="price"]').value, 10),
        stock: parseInt(form.querySelector('[name="stock"]').value, 10),
        image: form.querySelector('[name="image"]').value || "imagenes/Vintage graphic tee.jpg"
    };

    const productId = form.dataset.productId;
    const resp = await apiFetch(`${GATEWAY_URL}/api/v1/products${productId ? '/' + productId : ''}`, {
        method: productId ? "PUT" : "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (resp.ok) {
        alert("Producto agregado al catálogo exitosamente.");
        form.reset();
        window.location.hash = "#/";
    } else {
        alert(`Error: ${data.detail}`);
    }
};

// 5. COMPRA Y PAGOS IDEMPOTENTES (Hacia Orders y Payments Service)
window.confirmarCompra = async function() {
    if (window.compraEnCurso) return;
    const token = sessionStorage.getItem('bearer_token');
    if (!token) { window.location.hash = '#/login'; return; }
    if (!window.carrito.length) { alert('Tu carrito está vacío.'); return; }
    const user = JSON.parse(sessionStorage.getItem('user_info') || '{}');
    const storageKey = `compra-pendiente-${user.client_id}`;
    const items = window.carrito.map(i => ({product_id: i.product_id, quantity: i.quantity}));
    let draft = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    if (draft && JSON.stringify(items) !== draft.snapshot) {
        alert('Tienes una compra pendiente. Resuélvela desde Mis pedidos antes de iniciar otra.');
        window.location.hash = '#/mis-pedidos'; return;
    }
    draft = draft || {requestKey: crypto.randomUUID(), paymentKey: crypto.randomUUID(), snapshot: JSON.stringify(items)};
    sessionStorage.setItem(storageKey, JSON.stringify(draft));
    window.compraEnCurso = true;
    try {
        if (!draft.orderId) {
            const response = await apiFetch(`${GATEWAY_URL}/api/v1/orders`, {
                method: 'POST', headers: {'Content-Type':'application/json', Authorization:`Bearer ${token}`, 'Idempotency-Key':draft.requestKey},
                body: JSON.stringify({items})
            });
            const data = await response.json();
            if (!response.ok) {
                if (response.status < 500) sessionStorage.removeItem(storageKey);
                throw new Error(typeof data.detail === 'string' ? data.detail : 'Revisa las cantidades del pedido.');
            }
            draft.orderId = data.order_id;
            sessionStorage.setItem(storageKey, JSON.stringify(draft));
        }
        await window.pagarPedido(draft.orderId, draft.paymentKey);
    } catch (error) { alert(`${error.message} Puedes reintentar sin duplicar el pedido.`); }
    finally { window.compraEnCurso = false; }
};

window.pagarPedido = async function(orderId, paymentKey) {
    const user = JSON.parse(sessionStorage.getItem('user_info') || '{}');
    const storageKey = `compra-pendiente-${user.client_id}`;
    const draft = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    const response = await apiFetch(`${GATEWAY_URL}/api/v1/payments`, {
        method: 'POST', headers: {'Content-Type':'application/json', Authorization:`Bearer ${sessionStorage.getItem('bearer_token')}`},
        body: JSON.stringify({order_id:orderId, idempotency_key:paymentKey || `pay-order-${orderId}`})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'No se pudo procesar el pago.');
    if (draft && draft.orderId === orderId) {
        const current = JSON.stringify(window.carrito.map(i => ({product_id:i.product_id, quantity:i.quantity})));
        if (current === draft.snapshot) { window.carrito = []; localStorage.removeItem('carrito_eme'); }
        sessionStorage.removeItem(storageKey);
    }
    window.renderizarDrawers();
    window.cerrarCarrito();
    alert(`Pago de prueba aprobado para el pedido #${orderId}. No se realizó un cobro bancario.`);
    window.location.hash = '#/mis-pedidos';
    await window.cargarMisPedidosGraphQL();
};
window.reintentarPago = async function(id) {
    try { await window.pagarPedido(id); } catch (error) { alert(error.message); }
};

// 6. PANEL DE PEDIDOS Y ANULACIÓN (Hacia GraphQL Gateway y Orders Service)
window.cargarMisPedidosGraphQL = async function(offset = 0) {
    const token = sessionStorage.getItem('bearer_token');
    if (!token) {
        window.location.hash = "#/login";
        return;
    }

    // Recupera el ID si se perdió la respuesta al crear el pedido.
    const user = JSON.parse(sessionStorage.getItem('user_info') || '{}');
    const draftKey = `compra-pendiente-${user.client_id}`;
    const draft = JSON.parse(sessionStorage.getItem(draftKey) || 'null');
    if (draft && !draft.orderId) {
        try {
            const response = await apiFetch(`${GATEWAY_URL}/api/v1/orders`, {
                method: 'POST', headers: {'Content-Type':'application/json', Authorization:`Bearer ${token}`, 'Idempotency-Key':draft.requestKey},
                body: JSON.stringify({items:JSON.parse(draft.snapshot)})
            });
            if (response.ok) { draft.orderId = (await response.json()).order_id; sessionStorage.setItem(draftKey, JSON.stringify(draft)); }
            else if (response.status < 500) sessionStorage.removeItem(draftKey);
        } catch { /* El backend conserva la intención y la retoma al recuperarse. */ }
    }

    const query = `
        query {
            miPanelPedidos(limit: 10, offset: ${offset}) {
                totalOrders
                nextOffset
                warnings
                fullName
                email
                run
                address
                orders {
                    id
                    status
                    total
                    shippingAddress
                    cancelReason
                    items {
                        productName
                        quantity
                        unitPrice
                        category
                    }
                }
            }
        }
    `;

    const contenedor = document.getElementById('pedidos-graphql-root');
    if (!contenedor) return;
    const reintentar = () => {
        const aviso = document.createElement('p');
        aviso.setAttribute('role', 'alert');
        aviso.textContent = 'No fue posible cargar tus pedidos. ';
        const boton = document.createElement('button');
        boton.textContent = 'Reintentar';
        boton.addEventListener('click', () => window.cargarMisPedidosGraphQL(offset));
        aviso.append(boton);
        contenedor.replaceChildren(aviso);
    };

    contenedor.innerHTML = '<p role="status">Cargando tus pedidos...</p>';
    let result;
    try {
        const resp = await apiFetch(`${GATEWAY_URL}/api/graphql`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${token}`
            },
            body: JSON.stringify({ query })
        });
        if (resp.status === 401) return;
        result = await resp.json();
        if (!resp.ok || result.errors?.length || !result.data?.miPanelPedidos) {
            reintentar();
            return;
        }
    } catch {
        reintentar();
        return;
    }

    const panel = result.data.miPanelPedidos;
    contenedor.innerHTML = `
        <div class="perfil-box">
            <h3>Cliente: ${escapeHTML(panel.fullName)} (${escapeHTML(panel.run)})</h3>
            <p>Dirección de despacho registrada: <strong>${escapeHTML(panel.address)}</strong></p>
        </div>
        ${panel.warnings.map(w => `<p role="status">${escapeHTML(w)}</p>`).join('')}
        <p id="refund-feedback" role="status"></p>
        <div class="orders-list">
            ${panel.orders.length === 0 ? '<p>Aún no tienes pedidos registrados.</p>' : ''}
            ${panel.orders.map(o => `
                <div class="order-card">
                    <div class="order-header">
                        <strong>Pedido #${o.id}</strong> — Estado: <span class="status-${o.status}">${escapeHTML(o.status === "refunded" ? "REEMBOLSADO" : o.status.toUpperCase())}</span>
                        <span>Total Oficial: <strong>$${o.total.toLocaleString('es-CL')}</strong></span>
                    </div>
                    <ul>
                        ${o.items.map(i => `<li>${i.quantity}x ${escapeHTML(i.productName)} (${escapeHTML(i.category)}) - $${i.unitPrice.toLocaleString('es-CL')} c/u</li>`).join('')}
                    </ul>
                    ${o.cancelReason ? `<p class="cancel-msg">Motivo de anulación: ${escapeHTML(o.cancelReason)}</p>` : ''}
                    ${['pending', 'payment_pending'].includes(o.status) ? `<button onclick="reintentarPago(${o.id})">Pagar / reintentar pago de prueba</button>` : ''}
                    ${o.status === 'paid' ? `<button onclick="solicitarReembolso(${o.id}, this)">Reembolsar pago de prueba</button>` : ''}
                    ${['pending', 'cancelling'].includes(o.status) ? `<button class="btn-cancel" onclick="anularPedidoConMotivo(${o.id})">Anular Pedido</button>` : ''}
                </div>
            `).join('')}
        </div>
        <div class="pagination">
            ${offset > 0 ? `<button onclick="cargarMisPedidosGraphQL(${Math.max(0,offset-10)})">Anterior</button>` : ''}
            ${panel.nextOffset !== null ? `<button onclick="cargarMisPedidosGraphQL(${panel.nextOffset})">Siguiente</button>` : ''}
        </div>
    `;
};

window.anularPedidoConMotivo = async function(orderId) {
    const reason = prompt("Indica el motivo de anulación del pedido (mínimo 5 caracteres):");
    if (!reason) return;

    const token = sessionStorage.getItem('bearer_token');
    const resp = await apiFetch(`${GATEWAY_URL}/api/v1/orders/${orderId}/cancel`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({ reason })
    });

    const data = await resp.json();
    if (resp.ok) {
        alert(`Pedido #${orderId} anulado y stock devuelto al inventario.`);
        const user = JSON.parse(sessionStorage.getItem('user_info') || '{}');
        const key = `compra-pendiente-${user.client_id}`;
        const draft = JSON.parse(sessionStorage.getItem(key) || 'null');
        if (draft?.orderId === orderId) sessionStorage.removeItem(key);
        window.cargarMisPedidosGraphQL();
    } else {
        alert(`No se pudo anular: ${data.detail}`);
    }
};
window.cargarAdministracion = async function(offset = 0) {
    const target = document.getElementById('admin-productos');
    if (!target) return;
    if (sessionStorage.getItem('esAdmin') !== 'true') { target.textContent = 'Inicia sesión como administrador.'; return; }
    const response = await apiFetch(`${GATEWAY_URL}/api/v1/products?limit=20&offset=${offset}`);
    const data = await response.json();
    if (!response.ok) { target.textContent = 'No fue posible cargar los productos.'; return; }
    data.products.forEach(p => window.productosCatalogo.set(p.id,p));
    target.innerHTML = data.products.map(p => `<div class="admin-product-row">
        <strong>${escapeHTML(p.name)}</strong> — $${p.price.toLocaleString('es-CL')} — Stock: ${p.stock} ${p.available ? '' : '(Retirado)'}
        <button onclick="editarProducto(${p.id})">Editar</button>
        ${p.available ? `<button onclick="retirarProducto(${p.id})">Retirar del catálogo</button>` : ''}
    </div>`).join('') + `<div class="pagination">${offset ? `<button onclick="cargarAdministracion(${Math.max(0,offset-20)})">Anterior</button>` : ''}
        ${offset+20 < data.total ? `<button onclick="cargarAdministracion(${offset+20})">Siguiente</button>` : ''}</div>`;
};
window.editarProducto = function(id) {
    const p = window.productosCatalogo.get(id);
    const form = document.querySelector('.admin-container form');
    form.dataset.productId = String(id);
    for (const field of ['name','category','price','stock','image']) form.elements[field].value = p[field];
    form.querySelector('button[type="submit"]').textContent = 'GUARDAR CAMBIOS';
    form.scrollIntoView({behavior:'smooth'});
};
window.retirarProducto = async function(id) {
    if (!confirm('¿Retirar este producto del catálogo? Se conservará su historial.')) return;
    try {
        const response = await apiFetch(`${GATEWAY_URL}/api/v1/products/${id}`, {method:'DELETE',headers:{Authorization:`Bearer ${sessionStorage.getItem('bearer_token')}`}});
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'No fue posible retirar el producto.');
        await window.cargarAdministracion();
    } catch(error) { alert(error.message); }
};
window.guardarDeseo = function(id) {
    const p = window.productosCatalogo.get(id);
    if (p && !window.wishlist.some(i => i.id === id)) window.wishlist.push({id:p.id,name:p.name,price:p.price});
    localStorage.setItem('wishlist_eme', JSON.stringify(window.wishlist));
    window.renderizarDeseos();
};
window.quitarDeseo = function(id) {
    window.wishlist = window.wishlist.filter(p => p.id !== id);
    localStorage.setItem('wishlist_eme', JSON.stringify(window.wishlist)); window.renderizarDeseos();
};
window.renderizarDeseos = function() {
    const root = document.getElementById('wishlist-items');
    if (root) root.innerHTML = window.wishlist.length ? window.wishlist.map(p => `<p>${escapeHTML(p.name)} <button onclick="quitarDeseo(${Number(p.id)})">Quitar</button></p>`).join('') : '<p>No tienes artículos guardados.</p>';
};


window.solicitarReembolso = async function(orderId, button) {
    if (!confirm(`¿Reembolsar el pago de prueba del pedido #${orderId}?`)) return;
    const mensaje = document.getElementById('refund-feedback');
    button.disabled = true;
    mensaje.textContent = 'Procesando reembolso de prueba…';
    try {
        const response = await apiFetch(`${GATEWAY_URL}/api/v1/payments/${orderId}/refund`, {
            method: 'POST',
            headers: { Authorization: `Bearer ${sessionStorage.getItem('bearer_token')}` }
        });
        if (response.status === 401) return;
        if (!response.ok) {
            const error = await response.json();
            throw new Error(typeof error.detail === 'string' ? error.detail : 'No se pudo confirmar el reembolso.');
        }
        await window.cargarMisPedidosGraphQL();
    } catch (error) {
        mensaje.textContent = `${error.message} Vuelve a intentarlo desde este pedido.`;
    } finally {
        button.disabled = false;
    }
};
