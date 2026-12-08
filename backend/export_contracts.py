"""Exporta contratos desde el código sin iniciar servicios ni leer bases de datos."""
import json
import os
from pathlib import Path
import secrets
from run_system import ROOT, SECRET_NAMES

for name in [*SECRET_NAMES, 'VAULT_TOKEN']:
    os.environ.setdefault(name,secrets.token_urlsafe(32))

from gateway import app
from graphql_gateway import schema

folder=ROOT/'contracts'
folder.mkdir(exist_ok=True)
(folder/'openapi.json').write_text(json.dumps(app.openapi(),ensure_ascii=False,indent=2),encoding='utf-8')
(folder/'schema.graphql').write_text(schema.as_str(),encoding='utf-8')
print('Contratos exportados en contracts/')
