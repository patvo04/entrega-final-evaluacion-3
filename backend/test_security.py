from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sqlite3
import ssl
import uuid
import httpx
import pytest


def stock(client, product):
    return client.get('/api/v1/products', params={"ids":product['id']}).json()['products'][0]['stock']


def pay(client, tokens, order, key=None, who="cliente"):
    return client.post('/api/v1/payments', headers=tokens[who],
                       json={"order_id":order,"idempotency_key":key or str(uuid.uuid4())})


def test_catalogo_anonimo_y_campos_publicos(client):
    response = client.get('/api/v1/products?available=true')
    assert response.status_code == 200
    assert response.json()['products']
    assert set(response.json()['products'][0]) == {'id','name','category','price','stock','image','available'}
    assert response.headers['x-correlation-id']


@pytest.mark.parametrize('route', ['/api/v1/orders','/api/v1/orders/1'])
def test_operacion_protegida_sin_sesion(client, route):
    assert client.get(route).status_code == 401


def test_rol_cliente_no_admin_ni_con_cabeceras_falsas(client,tokens):
    response = client.post('/api/v1/products', headers={**tokens['cliente'],'X-User-Role':'admin'},
        json={'name':'Prenda','category':'Poleras','price':1000,'stock':5,'image':'imagenes/Vintage graphic tee.jpg'})
    assert response.status_code == 403


@pytest.mark.parametrize('port,route,method',[(9001,'/products','GET'),(9002,'/me','GET'),(9003,'/orders','GET'),
    (9004,'/payments/process','POST'),(8002,'/graphql','POST'),(8001,'/verify','GET'),(8001,'/internal-secrets','GET')])
def test_rechazo_acceso_directo(system,tokens,port,route,method):
    response = httpx.request(method,f'https://127.0.0.1:{port+system["offset"]}{route}',
        headers=tokens['cliente'],json={} if method=='POST' else None,verify=system['context'],trust_env=False)
    assert response.status_code == 403


def test_precio_y_propietario_desde_servidor(client,tokens,product):
    response = client.post('/api/v1/orders',headers={**tokens['cliente'],'X-Authenticated-Client-Id':'1','X-User-Role':'admin'},
        json={'items':[{'product_id':product['id'],'quantity':2,'price':1}],'total':1,'status':'paid'})
    assert response.status_code == 200
    order = response.json()['order_id']
    assert response.json()['total'] == 24690
    own = client.get(f'/api/v1/orders/{order}',headers=tokens['cliente'])
    assert own.status_code == 200 and own.json()['status'] == 'pending'
    assert client.get(f'/api/v1/orders/{order}',headers=tokens['otro']).status_code == 403
    assert client.post(f'/api/v1/orders/{order}/cancel',headers=tokens['otro'],json={'reason':'Pedido ajeno'}).status_code == 403
    assert pay(client,tokens,order,who='otro').status_code == 403
    listed = client.get('/api/v1/orders',headers=tokens['otro']).json()['orders']
    assert all(o['id'] != order for o in listed)


@pytest.mark.parametrize('quantity',[-1,0,1.5,True,101])
def test_cantidades_invalidas_no_alteran_stock(client,tokens,product,quantity):
    response=client.post('/api/v1/orders',headers=tokens['cliente'],json={'items':[{'product_id':product['id'],'quantity':quantity}]})
    assert response.status_code == 422
    assert stock(client,product) == 20


def test_stock_insuficiente_y_productos_repetidos(client,tokens,product):
    response=client.post('/api/v1/orders',headers=tokens['cliente'],json={'items':[{'product_id':product['id'],'quantity':21}]})
    assert response.status_code == 409
    response=client.post('/api/v1/orders',headers=tokens['cliente'],json={'items':[{'product_id':product['id'],'quantity':1}]*2})
    assert response.status_code == 422
    assert stock(client,product) == 20


def test_creacion_idempotente_y_conflicto_de_contenido(client,tokens,product):
    headers={**tokens['cliente'],'Idempotency-Key':str(uuid.uuid4())}
    body={'items':[{'product_id':product['id'],'quantity':1}]}
    a=client.post('/api/v1/orders',headers=headers,json=body)
    b=client.post('/api/v1/orders',headers=headers,json=body)
    assert a.json()['order_id'] == b.json()['order_id']
    assert stock(client,product) == 19
    body['items'][0]['quantity']=2
    assert client.post('/api/v1/orders',headers=headers,json=body).status_code == 409


def test_anulacion_idempotente_recupera_stock(client,tokens,product,order):
    for _ in range(2):
        response=client.post(f'/api/v1/orders/{order}/cancel',headers=tokens['cliente'],json={'reason':'Ya no lo necesito'})
        assert response.status_code == 200
    assert stock(client,product) == 20
    assert pay(client,tokens,order).status_code == 409


def test_pagos_duplicados_y_estado_pagado(client,tokens,product,order,system):
    key=str(uuid.uuid4())
    a,b,c=pay(client,tokens,order,key),pay(client,tokens,order,key),pay(client,tokens,order)
    assert a.status_code == b.status_code == c.status_code == 200
    assert a.json()['payment_id'] == b.json()['payment_id'] == c.json()['payment_id']
    assert 'Pago ya procesado' in b.json()['message']
    assert client.post(f'/api/v1/orders/{order}/cancel',headers=tokens['cliente'],json={'reason':'Intento anular pagado'}).status_code == 409
    with sqlite3.connect(system['data']/'payments.db') as conn:
        assert conn.execute('SELECT COUNT(*) FROM payment_operations WHERE order_id=?',(order,)).fetchone()[0] == 1


def test_misma_clave_pago_para_otro_pedido_rechazada(client,tokens,product,order):
    key=str(uuid.uuid4())
    assert pay(client,tokens,order,key).status_code == 200
    other=client.post('/api/v1/orders',headers=tokens['cliente'],json={'items':[{'product_id':product['id'],'quantity':1}]}).json()['order_id']
    assert pay(client,tokens,other,key).status_code == 409


def test_datos_de_pago_alterados_no_definen_importe(client,tokens,order):
    response=client.post('/api/v1/payments',headers=tokens['cliente'],json={
        'order_id':order,'idempotency_key':str(uuid.uuid4()),'amount':1,'total':1,'status':'approved'})
    assert response.status_code==200 and response.json()['amount']==12345


def test_pago_concurrente_no_duplica(client,tokens,order):
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses=list(pool.map(lambda _:pay(client,tokens,order),range(4)))
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    assert len({r.json()['payment_id'] for r in responses}) == 1


def test_pago_y_anulacion_concurrentes(client,tokens,product,order):
    with ThreadPoolExecutor(max_workers=2) as pool:
        payment=pool.submit(pay,client,tokens,order)
        cancel=pool.submit(client.post,f'/api/v1/orders/{order}/cancel',headers=tokens['cliente'],json={'reason':'Cancelar antes del pago'})
        p,c=payment.result(),cancel.result()
    state=client.get(f'/api/v1/orders/{order}',headers=tokens['cliente']).json()['status']
    assert state in ('paid','cancelled')
    assert (p.status_code,c.status_code) in ((200,409),(409,200))
    assert stock(client,product) == (19 if state == 'paid' else 20)


def test_graphql_agrega_y_no_muestra_pedidos_ajenos(client,tokens,order):
    query='{ miPanelPedidos(limit: 20) { fullName run totalOrders nextOffset warnings orders { id status total items { productName category } } } }'
    own=client.post('/api/graphql',headers=tokens['cliente'],json={'query':query})
    assert own.status_code == 200 and not own.json().get('errors'), own.text
    panel=own.json()['data']['miPanelPedidos']
    assert panel['run'] == '20.222.333-4'
    assert any(o['id']==order for o in panel['orders'])
    other=client.post('/api/graphql',headers=tokens['otro'],json={'query':query}).json()
    assert all(o['id'] != order for o in other['data']['miPanelPedidos']['orders'])


@pytest.mark.parametrize('query',[
    '{ a:miPanelPedidos {fullName} b:miPanelPedidos {fullName} }',
    '{ miPanelPedidos(limit: 100000) {orders{id}} }',
    '{ __schema { types { fields { type { ofType { name } } } } } }',
    'query A {miPanelPedidos{fullName}} query B {miPanelPedidos{fullName}}',
    '{ miPanelPedidos { passwordHash } }',
    '{ miPanelPedidos { orders { items { '+ ' '.join(f'a{i}:productName' for i in range(30)) +' } } } }',
    'query { ...Loop } fragment Loop on Query { ...Loop }',
])
def test_limites_y_campos_graphql(client,tokens,query):
    response=client.post('/api/graphql',headers=tokens['cliente'],json={'query':query})
    assert response.status_code == 200 and response.json().get('errors'), response.text


def test_paginacion_y_filtros(client,tokens):
    response=client.get('/api/v1/products?limit=1&offset=0')
    assert len(response.json()['products']) == 1
    assert client.get('/api/v1/products?available=incorrecto').status_code == 422
    assert client.get('/api/v1/orders?limit=500',headers=tokens['cliente']).status_code == 422


def test_edicion_y_baja_logica_con_historial(client,tokens,product,order):
    update={k:product[k] for k in ['name','category','price','stock','image']}
    update['price']=20000
    assert client.put(f'/api/v1/products/{product["id"]}',headers=tokens['admin'],json=update).status_code == 200
    assert client.delete(f'/api/v1/products/{product["id"]}',headers=tokens['admin']).status_code == 200
    assert client.get('/api/v1/products',params={'available':True,'ids':product['id']}).json()['products'] == []
    historical=client.get(f'/api/v1/orders/{order}',headers=tokens['cliente']).json()
    assert historical['items'][0]['unit_price'] == 12345


def test_logout_revoca_y_sesion_expira(client,system):
    def login():
        r=client.post('/api/v1/login',json={'email':'cliente@unab.cl','password':'cliente123'})
        return r.json()['token']
    token=login()
    headers={'Authorization':f'Bearer {token}'}
    assert client.post('/api/v1/logout',headers=headers).status_code == 200
    assert client.get('/api/v1/orders',headers=headers).status_code == 401
    token=login()
    with sqlite3.connect(system['data']/'auth.db') as conn:
        conn.execute('UPDATE sessions SET expires_at=0 WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),))
    assert client.get('/api/v1/orders',headers={'Authorization':f'Bearer {token}'}).status_code == 401


def test_validacion_no_devuelve_contrasenas(client):
    response=client.post('/api/v1/register',json={'email':'mal','password':'secreto-muy-largo'*20})
    assert response.status_code == 422
    assert 'secreto-muy-largo' not in response.text


def test_archivos_privados_no_publicados_y_cors(client):
    for route in ['/backend/clients.db','/.runtime/tls-key.pem','/start_all.ps1','/backend/auth_service.py']:
        assert client.get(route).status_code == 404
    response=client.options('/api/v1/orders',headers={'Origin':'https://sitio-ajeno.example','Access-Control-Request-Method':'GET'})
    assert 'access-control-allow-origin' not in response.headers


def test_tls_verifica_certificado(system):
    with pytest.raises(httpx.ConnectError):
        httpx.get(str(system['client'].base_url)+'/health',trust_env=False)


def test_reembolso_idempotente_propiedad_y_concurrencia(client, tokens, product, order, system):
    route = f'/api/v1/payments/{order}/refund'
    assert client.post(route).status_code == 401
    assert client.post(route, headers=tokens['cliente']).status_code == 409
    assert pay(client, tokens, order).status_code == 200
    assert client.post(route, headers=tokens['otro']).status_code == 403

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: client.post(route, headers=tokens['cliente']), range(2)))
    assert all(result.status_code == 200 for result in results)
    receipt = results[0].json()
    assert results[1].json() == receipt
    assert client.post(route, headers=tokens['cliente']).json() == receipt
    assert receipt['amount'] == product['price']
    assert client.get(f'/api/v1/orders/{order}', headers=tokens['cliente']).json()['status'] == 'refunded'
    assert pay(client, tokens, order).status_code == 409
    assert stock(client, product) == product['stock'] - 1
    with sqlite3.connect(system['data'] / 'payments.db') as conn:
        rows = conn.execute('SELECT id, amount, confirmed FROM refunds WHERE order_id=?', (order,)).fetchall()
    assert rows == [(receipt['refund_id'], product['price'], 1)]
