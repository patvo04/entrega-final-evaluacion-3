"""Carga reproducible de lectura REST/GraphQL con datos y procesos aislados."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import ssl
import subprocess
import sys
import threading
import time
import uuid
import httpx
import psutil

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--requests',type=int,default=120)
    parser.add_argument('--concurrency',type=int,default=5)
    parser.add_argument('--port-offset',type=int,default=22000)
    parser.add_argument('--output',type=Path,default=ROOT/'evidencias'/'carga.json')
    args=parser.parse_args()
    if not 1 <= args.requests <= 200 or not 1 <= args.concurrency <= 20:
        parser.error('Usa entre 1 y 200 solicitudes y entre 1 y 20 clientes concurrentes')
    run=ROOT/'.test-runs'/('load-'+uuid.uuid4().hex)
    runtime=run/'runtime'
    runtime.mkdir(parents=True)
    with open(run/'supervisor.log','w',encoding='utf-8') as log:
        manager=subprocess.Popen([sys.executable,str(ROOT/'backend'/'run_system.py'),
            '--runtime-dir',str(runtime),'--data-dir',str(run/'data'),'--port-offset',str(args.port_offset)],stdout=log,stderr=log)
        try:
            deadline=time.monotonic()+100
            while time.monotonic()<deadline:
                state=json.loads((runtime/'status.json').read_text()) if (runtime/'status.json').exists() else {}
                if state.get('status')=='ready':
                    break
                if manager.poll() is not None or state.get('status')=='error':
                    raise RuntimeError(f'No fue posible iniciar la carga; revisar {run}')
                time.sleep(.25)
            else:
                raise RuntimeError('Plazo de arranque agotado')
            tls=ssl.create_default_context(cafile=str(runtime/'tls-cert.pem'))
            with httpx.Client(base_url=state['url'],verify=tls,trust_env=False,timeout=20) as client:
                login=client.post('/api/v1/login',json={'email':'cliente@unab.cl','password':'cliente123'})
                login.raise_for_status()
                headers={'Authorization':'Bearer '+login.json()['token']}
                order=client.post('/api/v1/orders',headers=headers,json={'items':[{'product_id':1,'quantity':1}]})
                order.raise_for_status()
                catalog = client.get('/api/v1/products?available=true')
                catalog.raise_for_status()
                product_count = catalog.json()['total']
                query='{miPanelPedidos(limit:10){fullName orders{id status total items{productName category}}}}'
                processes=[psutil.Process(manager.pid),*psutil.Process(manager.pid).children(recursive=True)]
                def cpu_total():
                    total=0
                    for process in processes:
                        try:
                            t=process.cpu_times();total+=t.user+t.system
                        except psutil.Error:
                            pass
                    return total
                peak=[0]
                sampling=threading.Event()
                def sample():
                    while not sampling.is_set():
                        rss=0
                        for process in processes:
                            try:rss+=process.memory_info().rss
                            except psutil.Error:pass
                        peak[0]=max(peak[0],rss)
                        sampling.wait(.1)
                sampler=threading.Thread(target=sample,daemon=True)
                sampler.start()
                def request(index):
                    started=time.perf_counter()
                    endpoint='graphql' if index%2 else 'catalogo'
                    try:
                        r=client.post('/api/graphql',headers=headers,json={'query':query}) if index%2 else client.get('/api/v1/products?available=true')
                        valid=r.status_code==200 and not r.json().get('errors')
                        code=r.status_code
                    except httpx.RequestError:
                        valid,code=False,0
                    return {'endpoint':endpoint,'ms':(time.perf_counter()-started)*1000,'ok':valid,'status':code}
                before=cpu_total()
                start=time.perf_counter()
                with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                    results=list(pool.map(request,range(args.requests)))
                elapsed=time.perf_counter()-start
                cpu=cpu_total()-before
                sampling.set();sampler.join()
                def metrics(rows):
                    values=sorted(r['ms'] for r in rows)
                    return {'requests':len(rows),'p50_ms':round(values[len(values)//2],2),
                        'p95_ms':round(values[max(0,__import__('math').ceil(len(values)*.95)-1)],2),
                        'errors':sum(not r['ok'] for r in rows)}
                aggregate=metrics(results)
                report={'measured_at_utc':datetime.now(timezone.utc).isoformat(),
                    'environment':{'os':platform.platform(),'python':platform.python_version(),'logical_cpus':os.cpu_count(),
                                   'transport':'TLS verificado en todas las conexiones','service_processes':len(processes)},
                    'dataset':{'clients':2,'products':product_count,'orders':1,'items_per_order':1,'origin':'datos ficticios aislados'},
                    'concurrency':args.concurrency,'duration_seconds':round(elapsed,3),'throughput_rps':round(args.requests/elapsed,2),
                    **aggregate,'by_endpoint':{name:metrics([r for r in results if r['endpoint']==name]) for name in ('catalogo','graphql')},
                    'resources':{'cpu_seconds_process_tree':round(cpu,3),'average_cpu_percent_one_core':round(cpu/elapsed*100,2),
                        'peak_rss_mib_process_tree':round(peak[0]/1024**2,2)},
                    'objectives':{'p95_ms_max':2000,'throughput_rps_min':5,'errors_max':0},
                    'objectives_met':aggregate['p95_ms']<=2000 and args.requests/elapsed>=5 and aggregate['errors']==0,
                    'scope':'Lecturas locales de catálogo y panel GraphQL. No demuestra capacidad de producción ni justifica por sí sola ausencia de gRPC/analítica para otro caso.'}
                args.output.parent.mkdir(parents=True,exist_ok=True)
                args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps(report,ensure_ascii=False,indent=2))
        finally:
            (runtime/'stop').touch()
            try:manager.wait(timeout=30)
            except subprocess.TimeoutExpired:
                manager.terminate();manager.wait(timeout=15)


if __name__=='__main__':
    main()
