"""Comprueba la degradación real de GraphQL con Inventory demorado."""

import json
import os
from datetime import datetime
from pathlib import Path

import psutil

from test_browser import browser, expect


def test_panel_muestra_resultado_parcial_con_inventario_real(browser, system, order):
    viewport = {'width': 390, 'height': 844}
    context = browser.new_context(ignore_https_errors=True, viewport=viewport)
    inventory = next(
        child for child in psutil.Process(system['pid']).children()
        if 'inventory_service:app' in child.cmdline()
    )
    try:
        page = context.new_page()
        page.on('dialog', lambda dialog: dialog.accept())
        page.goto(str(system['client'].base_url) + '/#/login')
        page.locator('[name=email]').fill('cliente@unab.cl')
        page.locator('[name=password]').fill('cliente123')
        page.locator('button[type=submit]').click()
        page.wait_for_url('**/#/')
        inventory.suspend()
        try:
            with page.expect_response('**/api/graphql') as degraded:
                page.get_by_role('link', name='MIS PEDIDOS', exact=True).click()
            assert degraded.value.ok
            warning = page.get_by_text('Inventario no disponible', exact=False)
            expect(warning).to_be_visible()
            expect(page.locator('.order-card').first).to_contain_text(f'Pedido #{order}')
            folder = Path(os.getenv('EME_EVIDENCE_DIR', 'evidencias'))
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(folder / 'graphql-degradado.png'), full_page=True)
        finally:
            inventory.resume()
        with page.expect_response('**/api/graphql') as recovered:
            page.reload()
        expect(page.locator('.order-card').first).to_contain_text(f'Pedido #{order}')
        expect(warning).to_have_count(0)
        (folder / 'graphql-degradado.json').write_text(json.dumps({
            'test': 'test_panel_muestra_resultado_parcial_con_inventario_real',
            'time': datetime.now().astimezone().isoformat(), 'viewport': viewport, 'browser': browser.version,
            'order_id': order, 'dependency': 'Inventory suspendido y reanudado',
            'requests': [
                {'status': response.value.status, 'correlation': response.value.headers.get('x-correlation-id')}
                for response in (degraded, recovered)
            ],
            'result': 'Advertencia visible y pedido conservado. La advertencia desaparece al recuperar Inventory.',
        }, indent=2), encoding='utf-8')
    finally:
        context.close()
