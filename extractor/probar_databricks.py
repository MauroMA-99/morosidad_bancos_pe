"""
Prueba de conexión a Databricks. Solo lee: no crea ni modifica nada.

Sirve para confirmar que el .env es correcto y ver dónde podemos crear las tablas.
Ojo: en Free Edition el warehouse es 2X-Small y puede tardar en arrancar si está apagado.

Uso:
    python extractor/probar_databricks.py
"""

import sys

from consola import configurar
from credenciales import obtener

try:
    from databricks import sql
except ImportError:
    sys.exit("ERROR: falta la librería. Instálala con: pip install databricks-sql-connector")


def main():
    configurar()
    host, http_path, token = obtener()
    print(f"Conectando a {host} ...")
    print(f"  warehouse: {http_path}")

    with sql.connect(server_hostname=host, http_path=http_path, access_token=token) as con:
        cur = con.cursor()

        cur.execute("SELECT current_user(), current_catalog(), current_schema()")
        usuario, catalogo, esquema = cur.fetchone()
        print(f"OK. Usuario: {usuario} | catálogo actual: {catalogo} | esquema actual: {esquema}")

        cur.execute("SHOW CATALOGS")
        catalogos = [f[0] for f in cur.fetchall()]
        print(f"Catálogos visibles ({len(catalogos)}): {', '.join(catalogos)}")

        for c in catalogos:
            if c.startswith("__"):          # catálogos internos
                continue
            cur.execute(f"SHOW SCHEMAS IN `{c}`")
            esquemas = [f[0] for f in cur.fetchall()]
            print(f"  {c}: {', '.join(esquemas) if esquemas else '(sin esquemas)'}")

    print("Conexión cerrada.")


if __name__ == "__main__":
    main()
