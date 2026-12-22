import json, re, time, datetime as dt, pathlib, urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api.promiedos.com.ar/"
CACHE = pathlib.Path("cache"); CACHE.mkdir(exist_ok=True)
FUERA_ID = {"hd","beb","bdf","iage","hhbc","gcce","hgee","hcbe"}
FUERA = re.compile(r"portugal|primeira|eredivisie|holanda|pa[ií]ses bajos|liga mx|m[eé]xico|chile|reserva|femenin|promocional", re.I)

def pedir(ruta, vence=0):
    f = CACHE / (ruta.replace("/", "_") + ".json")
    if f.exists() and time.time() - f.stat().st_mtime < vence:
        return json.loads(f.read_text())
    try:
        req = urllib.request.Request(API + ruta, headers={"X-VER": "1.11.7.5", "User-Agent": "ZaFut"})
        datos = json.load(urllib.request.urlopen(req, timeout=30))
        f.write_text(json.dumps(datos))
        return datos
    except Exception as e:
        print(ruta, e)
        return json.loads(f.read_text()) if f.exists() else None

def liga(i):
    d = pedir(f"league/tables_and_fixtures/{i}", 240)
    if not d: return
    etapas = (d.get("games") or {}).get("filters") or []
    actual = next((n for n, e in enumerate(etapas) if e.get("selected")), -9)
    for n, e in enumerate(etapas):
        if e["key"] == "latest": continue
        copa = re.search(r"avos|octavos|cuartos|semi|final|tercer", e["name"], re.I)
        r = pedir(f"league/games/{i}/{e['key']}", 240 if copa or abs(n - actual) <= 1 else 21600)
        e["games"] = (r or {}).get("games", [])
    pathlib.Path(f"site/liga/{i}.json").write_text(json.dumps(d))

pathlib.Path("site/liga").mkdir(parents=True, exist_ok=True)
dias = {}
for clave, ruta in (("ayer","yesterday"), ("hoy","today"), ("mañana","tomorrow")):
    r = pedir("games/" + ruta)
    if r is None: raise SystemExit("No respondió Promiedos")
    dias[clave] = [l for l in r["leagues"] if l.get("id") not in FUERA_ID and not FUERA.search(l.get("name", ""))]
pathlib.Path("site/data.json").write_text(json.dumps({"actualizado": dt.datetime.now(dt.timezone.utc).isoformat(), "dias": dias}))

bloque = pathlib.Path("index.html").read_text(encoding="utf-8").split("const PAISES={")[1].split("};")[0]
with ThreadPoolExecutor(4) as grupo:
    list(grupo.map(liga, re.findall(r':([a-z]+)[,"]', bloque)))
