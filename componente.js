const CatalogoPage = () => `
    <section class="hero-drop" aria-label="Nueva colección Night's Over">
        <img class="hero-bg" src="/imagenes/imagen%20previa%20de%20prueba.jpg" alt="Colección urbana EME Studios frente a un mural" fetchpriority="high">
        <div class="hero-content">
            <div class="hero-copy">
                <span class="collection-number" aria-hidden="true">02</span>
                <div>
                    <span class="drop-tag">EL NUEVO DROP</span>
                    <h1>FW26 COLLECTION<br>NIGHT'S OVER</h1>
                    <a class="hero-link" href="#catalogo" onclick="irAlCatalogo(event)">DESCUBRE LA COLECCIÓN <span aria-hidden="true">↗</span></a>
                </div>
            </div>
            <div class="countdown-box" aria-label="Cuenta regresiva de la colección">
                <div><span id="dias">00</span><small>Días</small></div>
                <div><span id="horas">00</span><small>Horas</small></div>
                <div><span id="min">00</span><small>Minutos</small></div>
                <div><span id="seg">00</span><small>Segundos</small></div>
            </div>
        </div>
        <a class="hero-scroll" href="#catalogo" onclick="irAlCatalogo(event)">EXPLORAR EL CATÁLOGO <span aria-hidden="true">↓</span></a>
    </section>

    <section class="catalogo-section" id="catalogo" aria-labelledby="catalogo-title">
        <div class="section-heading">
            <div><span class="eyebrow">THE EVERYDAY EDIT</span><h2 id="catalogo-title">NUESTRA COLECCIÓN</h2></div>
            <p>Prendas para llevar a tu manera.<br><span>Precios en pesos chilenos.</span></p>
        </div>
        <div id="catalogo-grid" class="grid-productos">
            <p>Cargando prendas...</p>
        </div>
    </section>
`;

const HeaderComponent = () => `
    <header class="site-header">
        <div class="announcement-bar"><span>ENVÍO GRATIS DESDE $140.000</span><span class="announcement-brand">EME STUDIOS · NUEVA COLECCIÓN</span></div>
        <div class="header-main">
            <nav class="main-nav" aria-label="Navegación principal">
                <a href="#/">CATÁLOGO</a>
                <a href="#/mis-pedidos">MIS PEDIDOS</a>
                <a href="#/admin" id="admin-nav-item" style="display:none;">ADMIN</a>
            </nav>
            <a href="#/" class="brand" aria-label="EME Studios, inicio">EME STUDIOS</a>
            <div class="header-actions">
                <a href="#/login" class="header-login">INGRESAR</a>
                <button class="wishlist-toggle" onclick="abrirListaDeseos()" aria-label="DESEOS" title="Lista de deseos"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M6 4.5A1.5 1.5 0 0 1 7.5 3h9A1.5 1.5 0 0 1 18 4.5V21l-6-4-6 4z"/></svg></button>
                <button class="cart-toggle" onclick="abrirCarrito()" aria-label="CARRITO">CARRITO<span id="header-cart-count" aria-hidden="true"></span></button>
            </div>
        </div>
    </header>
`;

const FooterComponent = () => `
    <footer class="site-footer">
        <div class="footer-top"><a href="#/" class="footer-brand">EME STUDIOS</a><p>Prendas con carácter.<br>Tu estilo, tus reglas.</p><nav aria-label="Enlaces de pie de página"><a href="#/">Catálogo</a><a href="#/mis-pedidos">Mis pedidos</a><a href="#/login">Mi cuenta</a></nav></div>
        <div class="footer-bottom"><span>© 2026 EME STUDIOS</span><span>DISEÑADO PARA EL DÍA A DÍA.</span></div>
    </footer>
`;

const LoginPage = () => `
    <section class="auth-container" style="max-width: 420px; margin: 4rem auto; padding: 2rem; border: 1px solid #e0e0e0; background: #fff;">
        <h2 style="margin-bottom: 1rem; text-align: center;">INICIAR SESIÓN</h2>
        <form onsubmit="validarLogin(event)" style="display: flex; flex-direction: column; gap: 1rem;">
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Correo Electrónico</label>
                <input type="email" name="email" placeholder="correo@ejemplo.com" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Contraseña</label>
                <input type="password" name="password" placeholder="••••••••" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <button type="submit" class="btn-dark" style="padding: 12px; background: #111; color: #fff; border: none; cursor: pointer; font-weight: bold;">
                INGRESAR
            </button>
        </form>
        <p style="margin-top: 1.2rem; text-align: center; font-size: 0.9rem;">
            ¿No tienes cuenta? <a href="#/registro" style="color: #111; font-weight: bold;">Regístrate aquí</a>
        </p>

    </section>
`;

const RegistroPage = () => `
    <section class="auth-container" style="max-width: 460px; margin: 3rem auto; padding: 2rem; border: 1px solid #e0e0e0; background: #fff;">
        <h2 style="margin-bottom: 1rem; text-align: center;">CREAR CUENTA DE CLIENTE</h2>
        <form onsubmit="registrarUsuario(event)" style="display: flex; flex-direction: column; gap: 0.9rem;">
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Nombre Completo</label>
                <input type="text" name="full_name" placeholder="Ej: luca Alvarez" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">RUN (Dato restringido)</label>
                <input type="text" name="run" placeholder="Ej: 20.222.333-4" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Dirección de Despacho (Dato restringido)</label>
                <input type="text" name="address" placeholder="Calle, Número, Comuna" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Correo Electrónico</label>
                <input type="email" name="email" placeholder="correo@ejemplo.cl" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Contraseña</label>
                <input type="password" name="password" minlength="6" placeholder="Mínimo 6 caracteres" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <button type="submit" class="btn-dark" style="padding: 12px; background: #111; color: #fff; border: none; cursor: pointer; font-weight: bold;">
                REGISTRARME
            </button>
        </form>
        <p style="margin-top: 1rem; text-align: center; font-size: 0.9rem;">
            ¿Ya tienes cuenta? <a href="#/login" style="color: #111; font-weight: bold;">Inicia sesión</a>
        </p>
    </section>
`;

const MisPedidosPage = () => `
    <section class="pedidos-container" style="max-width: 900px; margin: 2.5rem auto; padding: 0 4%;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 1.5rem;">
            <div>
                <h2>MIS PEDIDOS Y PERFIL</h2>
                <small>Consulta el estado de tus compras</small>
            </div>
            <button onclick="cerrarSesion()" style="padding: 8px 14px; background: #eee; border: 1px solid #ccc; cursor: pointer;">
                Cerrar Sesión
            </button>
        </div>
        <div id="pedidos-graphql-root">
            <p>Cargando tus pedidos...</p>
        </div>
    </section>
`;

const AdminPage = () => `
    <section class="admin-container" style="max-width: 520px; margin: 3rem auto; padding: 2rem; border: 1px solid #e0e0e0; background: #fff;">
        <h2 style="margin-bottom: 0.5rem;">PANEL DE ADMINISTRACIÓN</h2>
        <p style="font-size: 0.85rem; color: #666; margin-bottom: 1.5rem;">
            Agrega, edita o retira prendas del catálogo.
        </p>
        <form onsubmit="crearProductoAdmin(event)" style="display: flex; flex-direction: column; gap: 1rem;">
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Nombre de la Prenda</label>
                <input type="text" name="name" placeholder="Ej: Heavyweight Hoodie Ash" required style="width:100%; padding:10px; border:1px solid #ccc;">
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Categoría</label>
                <select name="category" required style="width:100%; padding:10px; border:1px solid #ccc;">
                    <option value="Poleras">Poleras</option>
                    <option value="Polerones">Polerones</option>
                    <option value="Pantalones">Pantalones</option>
                    <option value="Sweaters">Sweaters</option>
                    <option value="Shorts">Shorts</option>
                    <option value="Chaquetas">Chaquetas</option>
                    <option value="Accesorios">Accesorios</option>
                </select>
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 1rem;">
                <div>
                    <label style="display:block; margin-bottom:4px; font-weight:600;">Precio Oficial ($ CLP)</label>
                    <input type="number" name="price" min="1" placeholder="69990" required style="width:100%; padding:10px; border:1px solid #ccc;">
                </div>
                <div>
                    <label style="display:block; margin-bottom:4px; font-weight:600;">Stock Inicial</label>
                    <input type="number" name="stock" min="0" placeholder="20" required style="width:100%; padding:10px; border:1px solid #ccc;">
                </div>
            </div>
            <div>
                <label style="display:block; margin-bottom:4px; font-weight:600;">Ruta de Imagen</label>
                <select name="image" required>
                    <option value="imagenes/Vintage graphic tee.jpg">Vintage Graphic Tee</option>
                    <option value="imagenes/cargo pants olive.jpg">Cargo Pants Olive</option>
                    <option value="imagenes/hodie black.jpg">Hoodie Black</option>
                    <option value="imagenes/Beanie Graphic Tee.jpg">Beanie Graphic</option>
                </select>
            </div>
            <button type="submit" class="btn-dark" style="padding: 12px; background: #111; color: #fff; border: none; cursor: pointer; font-weight: bold;">
                PUBLICAR PRENDA EN INVENTARIO
            </button>
        </form>
        <h3 style="margin-top:2rem">Productos registrados</h3>
        <div id="admin-productos"></div>
    </section>
`;
