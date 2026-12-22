import json, re, datetime as dt, pathlib, urllib.request

API = "https://api.promiedos.com.ar/games/"
HEADERS = {"x-ver": "1.11.7.5", "User-Agent": "futbol-sin-fines-de-lucro"}
IDS_FUERA = {"hd", "beb", "bdf"}  # Portugal, México, Chile
FUERA = re.compile(r"portugal|primeira|eredivisie|holanda|pa[ií]ses bajos|liga mx|m[eé]xico|chile", re.I)

hoy = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
dias = {}
for clave, delta in (("ayer", -1), ("hoy", 0), ("mañana", 1)):
    fecha = (hoy + dt.timedelta(delta)).strftime("%d-%m-%Y")
    pedido = urllib.request.Request(API + fecha, headers=HEADERS)
    ligas = json.load(urllib.request.urlopen(pedido, timeout=30))["leagues"]
    dias[clave] = [l for l in ligas if l.get("id") not in IDS_FUERA
                   and not FUERA.search(f"{l.get('name','')} {l.get('country_name','')}")]

pathlib.Path("site").mkdir(exist_ok=True)
pathlib.Path("site/data.json").write_text(json.dumps(
    {"actualizado": dt.datetime.now(dt.timezone.utc).isoformat(), "dias": dias}), encoding="utf-8")
