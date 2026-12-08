# EME Studios

**Versión evaluada — Entrega 3**

1. Abre Docker Desktop con contenedores Linux. Abre PowerShell en la carpeta que contiene `compose.yaml`.

2. Levanta los servicios y revisa su estado.

   ```powershell
   docker compose -p eme-u3 up --build -d
   docker compose -p eme-u3 ps -a
   ```

   `persistence` termina con código 0 después de inicializar SQLite. Los servicios del backend y Vault aparecen como `healthy`.

3. Abre [el estado del Gateway](https://127.0.0.1:8080/health), acepta el certificado local de la demo y comprueba que responda con `"status":"ok"`. En el mismo perfil del navegador, abre [la tienda](http://127.0.0.1:8081).

4. Para detener los servicios, ejecuta:

   ```powershell
   docker compose -p eme-u3 down
   ```
