"""Flujos de navegador reales; ejecutar tras instalar requirements-dev.txt y Edge."""
from pathlib import Path
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from urllib.parse import urlsplit

import psutil
import pytest
from playwright.sync_api import expect


@pytest.fixture(scope='module')
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        executable = os.getenv('EME_BROWSER_EXE')
        channel = os.getenv('EME_BROWSER_CHANNEL', 'msedge')
        options = {'channel': channel} if channel != 'bundled' else {}
        if executable:
            options = {'executable_path': executable}
        instance = p.chromium.launch(headless=True, **options)
        yield instance
        instance.close()


@pytest.mark.parametrize('viewport',[{'width':1366,'height':900},{'width':390,'height':844}])
def test_catalogo_carrito_deseos_login_y_compra(browser,system,viewport):
    context=browser.new_context(ignore_https_errors=True,viewport=viewport)
    page=context.new_page()
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('dialog',lambda dialog:dialog.accept())
    responses = []

    def record(response):
        path = urlsplit(response.url).path
        if path in ('/api/v1/products', '/api/v1/orders', '/api/v1/payments', '/api/graphql'):
            responses.append({
                'method': response.request.method, 'path': path, 'status': response.status,
                'correlation': response.headers.get('x-correlation-id'),
            })

    page.on('response', record)
    try:
        page.goto(str(system['client'].base_url))
        first_card = page.locator('.product-card').first
        first_card.wait_for()
        product = system['client'].get('/api/v1/products?available=true').json()['products'][0]
        formatted_price = f"${product['price']:,}".replace(',', '.')
        expect(first_card).to_contain_text(product['name'])
        expect(first_card).to_contain_text(formatted_price)
        expect(first_card).to_contain_text(f"Stock disponible: {product['stock']}")
        page.get_by_role('button',name='AGREGAR AL CARRITO').first.click()
        page.get_by_role('button',name='CARRITO',exact=True).click()
        expect(page.locator('#cartDrawer')).to_have_css('right','15px')
        expect(page.locator('#cart-items-container')).to_contain_text(f'Cantidad: 1 x {formatted_price}')
        expect(page.locator('#cart-total')).to_have_text(formatted_price)
        page.evaluate('cerrarCarrito()')
        page.get_by_role('button',name='GUARDAR').first.click()
        page.get_by_role('button',name='DESEOS').click()
        assert 'Vintage' in page.locator('#wishlist-items').inner_text()
        page.evaluate('cerrarListaDeseos()')
        page.get_by_role('link',name='INGRESAR',exact=True).click()
        page.locator('input[name=email]').fill('cliente@unab.cl')
        page.locator('input[name=password]').fill('cliente123')
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        page.get_by_role('button',name='CARRITO',exact=True).click()
        page.get_by_role('button',name='CONFIRMAR Y PAGAR (PRUEBA)',exact=True).click()
        page.wait_for_url('**/#/mis-pedidos')
        page.locator('.order-card').first.wait_for()
        expect(page.locator('#cartDrawer')).to_have_css('right','-450px')
        assert 'PAID' in page.locator('.orders-list').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        order = page.locator('.order-card').first
        order_id = int(re.search(r'Pedido #(\d+)', order.inner_text()).group(1))
        page.reload()
        expect(page.locator('.order-card').first).to_contain_text(f'Pedido #{order_id}')
        expect(page.locator('.order-card').first).to_contain_text('PAID')

        with closing(sqlite3.connect(system['data'] / 'orders.db')) as conn:
            stored = conn.execute('SELECT id, status, total FROM orders WHERE id=?', (order_id,)).fetchone()
        assert stored and stored[1] == 'paid'
        with closing(sqlite3.connect(system['data'] / 'payments.db')) as conn:
            payment = conn.execute(
                'SELECT status, amount, confirmed FROM payment_operations WHERE order_id=?', (order_id,)
            ).fetchall()
        assert payment == [('approved', stored[2], 1)]

        path = Path(os.getenv('EME_EVIDENCE_DIR', 'evidencias'))
        path.mkdir(parents=True, exist_ok=True)
        prefix = path / f'flujo-{viewport["width"]}'
        page.screenshot(path=str(prefix.with_suffix('.png')), full_page=True)
        ids = {r['correlation'] for r in responses if r['correlation']}
        events = []
        for log in sorted(system['runtime'].glob('*.log')):
            for line in log.read_text(encoding='utf-8', errors='replace').splitlines():
                match = re.search(r'event=([a-z_]+) correlation=([a-zA-Z0-9_-]+)', line)
                if match and match[2] in ids:
                    events.append({'service': log.stem, 'event': match[1], 'correlation': match[2]})
        prefix.with_suffix('.json').write_text(json.dumps({
            'test': 'test_catalogo_carrito_deseos_login_y_compra',
            'time': datetime.now().astimezone().isoformat(), 'browser': browser.version,
            'viewport': viewport, 'role': 'cliente demo', 'requests': responses, 'events': events,
            'order': {'id': stored[0], 'status': stored[1], 'total': stored[2]},
            'confirmed_payments': len(payment),
        }, indent=2), encoding='utf-8')
        route = f'/api/v1/payments/{order_id}/refund'
        with page.expect_response(lambda response: urlsplit(response.url).path == route) as completed:
            page.get_by_role('button', name='Reembolsar pago de prueba').first.click()
        response = completed.value
        assert response.ok
        correlation = response.headers.get('x-correlation-id')
        assert correlation
        expect(page.locator('.order-card').first).to_contain_text('REEMBOLSADO')
        page.reload()
        expect(page.locator('.order-card').first).to_contain_text('REEMBOLSADO')
        with closing(sqlite3.connect(system['data'] / 'payments.db')) as conn:
            refunds = conn.execute(
                'SELECT id, amount, confirmed FROM refunds WHERE order_id=?', (order_id,)
            ).fetchall()
        assert len(refunds) == 1 and refunds[0][1:] == (stored[2], 1)
        with closing(sqlite3.connect(system['data'] / 'orders.db')) as conn:
            assert conn.execute('SELECT status FROM orders WHERE id=?', (order_id,)).fetchone() == ('refunded',)
        page.screenshot(path=str(path / f'reembolso-{viewport["width"]}.png'), full_page=True)
        (path / f'reembolso-{viewport["width"]}.json').write_text(json.dumps({
            'viewport': viewport, 'time': datetime.now().astimezone().isoformat(), 'browser': browser.version,
            'page_action': 'Reembolsar pago de prueba', 'path': route, 'http_status': response.status,
            'correlation': correlation,
            'refund_id': refunds[0][0], 'amount': refunds[0][1],
            'events': [
                {'service': log.stem, 'event': event}
                for log in system['runtime'].glob('*.log')
                for event in re.findall(
                    rf'event=([a-z_]+) correlation={re.escape(correlation)}\b',
                    log.read_text(encoding='utf-8', errors='replace'),
                )
            ],
            'persisted': {'order_status': 'refunded', 'confirmed_refunds': len(refunds)},
        }, indent=2), encoding='utf-8')
        page.get_by_role('button',name='Cerrar Sesión').click()
        page.wait_for_url('**/#/login')
        assert not errors,errors
    finally:
        context.close()


def test_admin_edita_y_retira_producto_con_apostrofo(browser,system,product):
    context=browser.new_context(ignore_https_errors=True)
    page=context.new_page()
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('dialog',lambda dialog:dialog.accept())
    try:
        page.goto(str(system['client'].base_url)+'/#/login')
        page.locator('input[name=email]').fill('admin@emestudios.com')
        page.locator('input[name=password]').fill('admin123')
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        page.get_by_role('link',name='ADMIN',exact=True).click()
        edit = page.locator(f'button[onclick="editarProducto({product["id"]})"]')
        page.locator('.admin-product-row').first.wait_for()
        if not edit.count():
            next_page = page.locator('#admin-productos').get_by_role('button', name='Siguiente')
            with page.expect_response(lambda r: '/api/v1/products?limit=20&offset=' in r.url):
                next_page.click(timeout=5000)
            expect(edit).to_be_visible()
        edit.click()
        assert page.locator('input[name=name]').input_value()==product['name']
        page.locator('input[name=price]').fill('25000')
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        page.get_by_role('link',name='ADMIN',exact=True).click()
        edit = page.locator(f'button[onclick="editarProducto({product["id"]})"]')
        page.locator('.admin-product-row').first.wait_for()
        if not edit.count():
            next_page = page.locator('#admin-productos').get_by_role('button', name='Siguiente')
            with page.expect_response(lambda r: '/api/v1/products?limit=20&offset=' in r.url):
                next_page.click(timeout=5000)
            expect(edit).to_be_visible()
        with page.expect_response(lambda r: r.request.method == 'DELETE' and r.url.endswith(f'/products/{product["id"]}')) as result:
            page.locator(f'button[onclick="retirarProducto({product["id"]})"]').click()
        assert result.value.ok
        with closing(sqlite3.connect(system['data'] / 'inventory.db')) as conn:
            updated = conn.execute('SELECT price, available FROM products WHERE id=?', (product['id'],)).fetchone()
        assert updated == (25000, 0)
        assert not errors,errors
    finally:
        context.close()


@pytest.mark.parametrize('width',[1920,1366,768,390,320])
def test_portada_imagenes_y_adaptacion_responsiva(browser,system,width):
    context=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':900 if width>800 else 844})
    page=context.new_page()
    failed_images=[]
    page.on('response',lambda response:failed_images.append(response.url) if '/imagenes/' in response.url and response.status>=400 else None)
    try:
        page.goto(str(system['client'].base_url))
        page.locator('.product-card').first.wait_for()
        expect(page.locator('.hero-bg')).to_have_js_property('complete',True)
        assert page.locator('.hero-bg').evaluate('(image) => image.naturalWidth > 0')
        assert page.locator('.hero-drop').bounding_box()['height']>=650
        for link in ['CATÁLOGO','MIS PEDIDOS','INGRESAR']:
            rect=page.get_by_role('link',name=link,exact=True).bounding_box()
            assert rect and rect['x']>=0 and rect['x']+rect['width']<=width
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        folder=Path(os.getenv('EME_EVIDENCE_DIR', 'evidencias'))
        folder.mkdir(parents=True, exist_ok=True)
        if width in (1920,390):
            page.screenshot(path=str(folder/f'portada-{width}.png'))
        page.locator('#catalogo').scroll_into_view_if_needed()
        for image in page.locator('.product-card img').all():
            image.scroll_into_view_if_needed()
            expect(image).to_have_js_property('complete',True)
            assert image.evaluate('(image) => image.naturalWidth > 0')
        if width in (1366, 390):
            cards = page.locator('.product-card')
            expect(cards).to_have_count(12)
            first_page = set(cards.locator('h3').all_text_contents())
            page.locator('#catalogo-grid').get_by_role('button', name='Siguiente').click()
            expect(cards.last.locator('h3')).to_have_text('Polerón Verde Bosque')
            expect(cards).to_have_count(12)
            assert not first_page.intersection(cards.locator('h3').all_text_contents())
            for image in cards.locator('img').all()[-4:]:
                image.scroll_into_view_if_needed()
                expect(image).to_have_js_property('complete', True)
                assert '/imagenes/coleccion/' in image.evaluate('(img) => img.currentSrc')
                assert image.evaluate('(img) => img.naturalWidth > 0')
            expect(page.locator('#catalogo-grid').get_by_role('button', name='Siguiente')).to_have_count(0)
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(folder / f'catalogo-pagina-2-{width}.png'), full_page=True)
            page.locator('#catalogo-grid').get_by_role('button', name='Anterior').click()
            expect(cards.first.locator('h3')).to_have_text('Vintage Graphic Tee')
        assert not failed_images, failed_images
        if width in (1920,390):
            page.locator('#catalogo').scroll_into_view_if_needed()
            page.screenshot(path=str(folder/f'catalogo-{width}.png'))
    finally:
        context.close()

@pytest.mark.parametrize('viewport', [{'width': 1366, 'height': 900}, {'width': 390, 'height': 844}])
def test_panel_pedidos_recupera_la_conexion(browser, system, viewport):
    context = browser.new_context(ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        page.goto(str(system['client'].base_url) + '/#/mis-pedidos')
        page.wait_for_url('**/#/login')
        page.locator('input[name=email]').fill('cliente@unab.cl')
        page.locator('input[name=password]').fill('cliente123')
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        panel = '**/api/graphql'
        page.route(panel, lambda route: route.abort())
        page.get_by_role('link', name='MIS PEDIDOS', exact=True).click()
        error = page.locator('#pedidos-graphql-root').get_by_role('alert')
        expect(error).to_contain_text('No fue posible cargar tus pedidos')
        page.unroute(panel)
        error.get_by_role('button', name='Reintentar').click()
        expect(page.locator('.perfil-box')).to_be_visible()
    finally:
        context.close()

@pytest.mark.parametrize('viewport', [{'width': 1366, 'height': 900}, {'width': 390, 'height': 844}])
def test_catalogo_recupera_inventario_real(browser, system, viewport):
    supervisor = psutil.Process(system['pid'])
    inventory = next(
        child for child in supervisor.children() if 'inventory_service:app' in child.cmdline()
    )
    context = browser.new_context(ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        inventory.suspend()
        try:
            with page.expect_response(lambda r: urlsplit(r.url).path == '/api/v1/products') as failed:
                page.goto(str(system['client'].base_url))
            assert failed.value.status >= 500
            alert = page.locator('#catalogo-grid').get_by_role('alert')
            expect(alert).to_contain_text('No pudimos cargar la colección')
            folder = Path(os.getenv('EME_EVIDENCE_DIR', 'evidencias'))
            folder.mkdir(parents=True, exist_ok=True)
            page.locator('#catalogo').scroll_into_view_if_needed()
            page.screenshot(path=str(folder / f'inventory-demorado-{viewport["width"]}.png'))
        finally:
            inventory.resume()
        with page.expect_response(lambda r: urlsplit(r.url).path == '/api/v1/products') as recovered:
            alert.get_by_role('button', name='Reintentar').click()
        assert recovered.value.ok
        expect(page.locator('.product-card')).to_have_count(12)
        traces = [
            {'status': result.value.status, 'correlation': result.value.headers.get('x-correlation-id')}
            for result in (failed, recovered)
        ]
        (folder / f'inventory-demorado-{viewport["width"]}.json').write_text(json.dumps({
            'viewport': viewport, 'time': datetime.now().astimezone().isoformat(),
            'browser': browser.version, 'condition': 'Proceso Inventory suspendido y reanudado',
            'path': '/api/v1/products', 'requests': traces, 'recovered_cards': 12,
        }, indent=2), encoding='utf-8')
    finally:
        context.close()


@pytest.mark.parametrize('viewport', [{'width': 1366, 'height': 900}, {'width': 390, 'height': 844}])
def test_registro_privacidad_y_sesion_expirada(browser, system, order, viewport):
    context = browser.new_context(ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        page.on('dialog', lambda dialog: dialog.accept())
        base = str(system['client'].base_url)
        email = f"registro-{viewport['width']}@pruebas.example"
        password = 'SoloDemo-U3-33'
        page.goto(base + '/#/registro')
        for field, value in {
            'full_name': 'Persona Prueba', 'run': '20.222.333-4', 'address': 'Dirección ficticia',
            'email': email, 'password': password,
        }.items():
            page.locator(f'[name={field}]').fill(value)
        page.get_by_role('button', name='REGISTRARME').click()
        page.wait_for_url('**/#/login')
        page.locator('[name=email]').fill(email)
        page.locator('[name=password]').fill(password)
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        page.get_by_role('link', name='MIS PEDIDOS', exact=True).click()
        expect(page.locator('.perfil-box')).to_contain_text('Persona Prueba')
        expect(page.locator('.orders-list')).to_contain_text('Aún no tienes pedidos registrados')
        expect(page.locator('.order-card')).to_have_count(0)
        with closing(sqlite3.connect(system['data'] / 'auth.db')) as conn:
            conn.execute('UPDATE sessions SET expires_at=0 WHERE json_extract(user_json, \'$.email\')=?', (email,))
            conn.commit()
        with page.expect_response(lambda r: urlsplit(r.url).path == '/api/graphql') as expired:
            page.reload()
        assert expired.value.status == 401
        page.wait_for_url('**/#/login')
    finally:
        context.close()


def test_anulacion_desde_panel_restaura_stock(browser, system, product, order):
    context = browser.new_context(ignore_https_errors=True)
    try:
        page = context.new_page()
        page.on('dialog', lambda dialog: dialog.accept('Anulación de prueba') if dialog.type == 'prompt' else dialog.accept())
        page.goto(str(system['client'].base_url) + '/#/login')
        page.locator('[name=email]').fill('cliente@unab.cl')
        page.locator('[name=password]').fill('cliente123')
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        page.get_by_role('link', name='MIS PEDIDOS', exact=True).click()
        card = page.locator('.order-card').filter(has_text=f'Pedido #{order} —')
        card.get_by_role('button', name='Anular Pedido').click()
        expect(card).to_contain_text('CANCELLED')
        with closing(sqlite3.connect(system['data'] / 'inventory.db')) as conn:
            assert conn.execute('SELECT stock FROM products WHERE id=?', (product['id'],)).fetchone() == (product['stock'],)
    finally:
        context.close()
