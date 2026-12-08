"""Inyección controlada de fallos en fronteras entre servicios, sin tocar datos del usuario."""
import asyncio
import importlib
import json
import secrets
import sqlite3
import sys
import time
import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


@pytest.fixture
def modules(monkeypatch,tmp_path):
    from run_system import SECRET_NAMES
    for name in [*SECRET_NAMES,'VAULT_TOKEN']:
        monkeypatch.setenv(name,secrets.token_urlsafe(24))
    import database
    monkeypatch.setattr(database,'BASE_DIR',str(tmp_path))
    database.init_all_databases()
    result={'database':database}
    for name in ['inventory_service','orders_service','payments_service','graphql_gateway']:
        result[name]=importlib.reload(importlib.import_module(name))
    return result


def mock_network(modules,monkeypatch,fail_release=False,lose_reserve=False,lose_mark=False,inventory_down=False,lose_refund=False):
    inv,orders=modules['inventory_service'],modules['orders_service']
    failures={'reserve':lose_reserve,'release':fail_release,'mark':lose_mark,'refund':lose_refund}

    async def network(method,url,**kwargs):
        headers=kwargs.get('headers',{})
        client=headers.get('X-Authenticated-Client-Id','2')
        if url.endswith('/me'):
            data={'id':2,'email':'cliente@unab.cl','full_name':'Cliente Ficticio','run':'20.222.333-4','address':'Dirección ficticia','role':'cliente'}
        elif url.endswith('/reserve-stock'):
            data=inv.reserve_stock(inv.Reservation(**kwargs['json']))
            if failures['reserve']:
                failures['reserve']=False
                raise HTTPException(504,'Respuesta perdida después de reservar')
        elif url.endswith('/release-stock'):
            if failures['release']:
                failures['release']=False
                raise HTTPException(503,'Inventario sin respuesta')
            data=inv.release_stock(inv.Reservation(**kwargs['json']))
        elif url.endswith('/claim-payment'):
            data=orders.claim_payment(int(url.split('/')[-2]),client,headers['X-Payment-Key'])
        elif url.endswith('/mark-paid'):
            data=orders.mark_order_paid(int(url.split('/')[-2]),client,headers['X-Payment-Key'])
            if failures['mark']:
                failures['mark']=False
                raise HTTPException(504,'Respuesta perdida después de confirmar pago')
        elif url.endswith('/mark-refunded'):
            data = orders.mark_order_refunded(int(url.split('/')[-2]), client)
            if failures['refund']:
                failures['refund'] = False
                raise HTTPException(504, 'Respuesta perdida después de marcar el reembolso')
        elif '/internal/orders/' in url:
            data=orders.payment_order(int(url.split('/')[-1]),client)
        elif url.endswith('/orders'):
            data=orders.list_orders(client,'cliente',10,0)
        elif url.endswith('/products'):
            if inventory_down:
                raise HTTPException(503,'Inventario no disponible')
            data=inv.list_products(None,100,0,kwargs.get('params',{}).get('ids'))
        else:
            raise AssertionError('Integración inesperada')
        return httpx.Response(200,json=data)

    for name in ['orders_service','payments_service','graphql_gateway']:
        monkeypatch.setattr(modules[name],'call',network)


def create(modules,key='request-test'):
    orders=modules['orders_service']
    return asyncio.run(orders.create_order(orders.CreateOrderRequest(items=[{'product_id':1,'quantity':1}]),'2','cliente@unab.cl',key))


def test_reserva_con_respuesta_perdida_se_retoma_sin_descontar_dos_veces(modules,monkeypatch):
    mock_network(modules,monkeypatch,lose_reserve=True)
    with pytest.raises(HTTPException) as exc:
        create(modules)
    assert exc.value.status_code == 504
    order=create(modules)
    with modules['database'].db('inventory.db') as conn:
        assert conn.execute('SELECT stock FROM products WHERE id=1').fetchone()[0] == 14
    with modules['database'].db('orders.db') as conn:
        assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 1
        assert conn.execute('SELECT COUNT(*) FROM order_items').fetchone()[0] == 1
    assert order['status']=='pending'


def test_anulacion_pendiente_recupera_stock_al_reintentar(modules,monkeypatch):
    mock_network(modules,monkeypatch,fail_release=True)
    order=create(modules)['order_id']
    orders=modules['orders_service']
    req=orders.CancelOrderRequest(reason='Motivo de prueba')
    with pytest.raises(HTTPException):
        asyncio.run(orders.cancel_order(order,req,'2','cliente'))
    with modules['database'].db('orders.db') as conn:
        assert conn.execute('SELECT status FROM orders WHERE id=?',(order,)).fetchone()[0]=='cancelling'
    asyncio.run(orders.cancel_order(order,req,'2','cliente'))
    asyncio.run(orders.cancel_order(order,req,'2','cliente'))
    with modules['database'].db('inventory.db') as conn:
        assert conn.execute('SELECT stock FROM products WHERE id=1').fetchone()[0]==15


def test_pago_aprobado_con_respuesta_perdida_no_repite_autorizacion(modules,monkeypatch):
    mock_network(modules,monkeypatch,lose_mark=True)
    order=create(modules)['order_id']
    payments=modules['payments_service']
    calls=[]
    original=payments.provider.authorize
    def authorize(*args):
        calls.append(args)
        return original(*args)
    monkeypatch.setattr(payments.provider,'authorize',authorize)
    req=payments.PaymentRequest(order_id=order,idempotency_key='payment-test')
    with pytest.raises(HTTPException):
        asyncio.run(payments.process_payment(req,'2'))
    result=asyncio.run(payments.process_payment(req,'2'))
    assert result['status']=='approved' and len(calls)==1
    with modules['database'].db('payments.db') as conn:
        assert conn.execute('SELECT confirmed FROM payment_operations').fetchone()[0]==1


def test_graphql_mantiene_historial_si_inventario_cae(modules,monkeypatch):
    mock_network(modules,monkeypatch)
    create(modules)
    mock_network(modules,monkeypatch,inventory_down=True)
    gql=modules['graphql_gateway']
    with TestClient(gql.app) as client:
        response=client.post('/graphql',headers={'X-Service-Secret':__import__('os').environ['GRAPHQL_SECRET'],
            'X-Authenticated-Client-Id':'2'},json={'query':'{miPanelPedidos {warnings orders{id items{productName category}}}}'})
    panel=response.json()['data']['miPanelPedidos']
    assert panel['warnings'] and panel['orders'][0]['items'][0]['productName']


def test_rate_limit_y_limite_del_cuerpo(monkeypatch):
    from common import make_app
    monkeypatch.setenv('API_RATE_LIMIT','2')
    app=make_app('Rate limit test',public=True)
    @app.get('/api/test')
    def endpoint():
        return {'ok':True}
    with TestClient(app) as client:
        assert client.get('/api/test').status_code==200
        assert client.get('/api/test').status_code==200
        response=client.get('/api/test')
        assert response.status_code==429 and response.headers['retry-after']=='60'
        assert client.post('/oversized',content=b'x'*65537).status_code==413


def test_claves_por_alcance_no_autorizan_escritura(modules):
    import os
    with TestClient(modules['inventory_service'].app) as client:
        headers={'X-Service-Secret':os.environ['INVENTORY_SECRET'],'X-User-Role':'admin'}
        assert client.post('/products',headers=headers,json={'name':'Prenda','category':'Poleras','price':1000,'stock':2,'image':'imagenes/Vintage graphic tee.jpg'}).status_code==403
        assert client.post('/reserve-stock',headers=headers,json={'reservation_key':'x','items':[{'product_id':1,'quantity':1}]}).status_code==403


def test_migracion_no_borra_historial_y_hash_usa_sal_individual(modules):
    db=modules['database']
    first,second=db.hash_password('prueba123'),db.hash_password('prueba123')
    assert first!=second and db.verify_password('prueba123',first)
    assert not db.verify_password('otra-clave',first)
    legacy=__import__('hashlib').pbkdf2_hmac('sha256',b'prueba123',b'eme_studios_salt_2026',100000).hex()
    assert db.verify_password('prueba123',legacy)
    db.init_all_databases()
    db.init_all_databases()
    with db.db('inventory.db') as conn:
        assert conn.execute('SELECT COUNT(*) FROM products').fetchone()[0] == 24
        images = conn.execute("SELECT image FROM products WHERE image LIKE 'imagenes/coleccion/%'").fetchall()
        assert len({row['image'] for row in images}) == 20
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        assert all((root / row['image']).is_file() for row in images)


def test_migracion_de_imagenes_conserva_precios_stock_e_historial(modules,monkeypatch):
    from pathlib import Path
    mock_network(modules,monkeypatch)
    order=create(modules)['order_id']
    database=modules['database']
    with database.db('orders.db',write=True) as conn:
        conn.execute("UPDATE order_items SET product_name='Nombre histórico original' WHERE order_id=?",(order,))
    with database.db('inventory.db',write=True) as conn:
        before=dict(conn.execute('SELECT * FROM products WHERE id=1').fetchone())
        conn.execute("UPDATE products SET name='Roots Shadow Oversized Tee',image='imagenes/polera1.jpg' WHERE id=1")
    database.migrate_databases()
    database.migrate_databases()
    with database.db('inventory.db') as conn:
        after=dict(conn.execute('SELECT * FROM products WHERE id=1').fetchone())
    for field in ('id','price','stock','available'):
        assert before[field]==after[field]
    assert (Path(__file__).resolve().parent.parent / after['image']).is_file()
    with database.db('orders.db') as conn:
        assert conn.execute('SELECT product_name FROM order_items WHERE order_id=?',(order,)).fetchone()[0]=='Nombre histórico original'

def test_reembolso_se_recupera_despues_de_perder_confirmacion(modules, monkeypatch):
    mock_network(modules, monkeypatch, lose_refund=True)
    order_id = create(modules)['order_id']
    payments = modules['payments_service']
    asyncio.run(payments.process_payment(
        payments.PaymentRequest(order_id=order_id, idempotency_key='pago-ficticio'), '2'
    ))
    with pytest.raises(HTTPException) as error:
        asyncio.run(payments.refund_payment(order_id, '2'))
    assert error.value.status_code == 504
    receipt = asyncio.run(payments.refund_payment(order_id, '2'))
    with modules['database'].db('payments.db') as conn:
        rows = conn.execute('SELECT id, confirmed FROM refunds WHERE order_id=?', (order_id,)).fetchall()
        assert [tuple(row) for row in rows] == [(receipt['refund_id'], 1)]
