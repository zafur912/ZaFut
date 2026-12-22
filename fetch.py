"""Genera los JSON de ZaFut para GitHub Pages (sin dependencias externas)."""
import datetime as dt
import json
import pathlib
import re
import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parent
API = "https://api.promiedos.com.ar/"
CACHE = ROOT / "cache"
SITE = ROOT / "site"
FUERA_ID = {"hd", "beb", "bdf", "iage", "hhbc", "gcce", "hgee", "hcbe"}
FUERA = re.compile(r"portugal|primeira|eredivisie|holanda|pa[ií]ses bajos|liga mx|m[eé]xico|chile|reserva|femenin|promocional", re.I)
HEADERS = {"X-VER": "1.11.7.5", "User-Agent": "Mozilla/5.0 (compatible; ZaFut/2.0)", "Accept": "application/json", "Cache-Control": "no-cache"}


def ahora():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def leer(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def escribir(f, datos):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(f)


def pedir(ruta, vence=0, validar=lambda d: isinstance(d, dict)):
    """Retorna (datos, origen, fecha de descarga). No marca la caché como nueva."""
    f = CACHE / (ruta.replace("/", "_") + ".json")
    previo = leer(f)
    if isinstance(previo, dict) and "_cache_payload" in previo:
        respaldo = previo["_cache_payload"]
        fecha = previo.get("descargado")
    else:
        respaldo = previo
        fecha = dt.datetime.fromtimestamp(f.stat().st_mtime, dt.timezone.utc).isoformat() if f.exists() else None
    if f.exists() and validar(respaldo) and time.time() - f.stat().st_mtime < vence:
        return respaldo, "reciente", fecha
    for intento in range(2):
        try:
            req = urllib.request.Request(API + ruta, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=18) as response:
                datos = json.load(response)
            if not validar(datos):
                raise ValueError("La respuesta no contiene la estructura esperada")
            fecha = ahora()
            escribir(f, {"_cache_payload": datos, "descargado": fecha})
            return datos, "api", fecha
        except (OSError, ValueError) as e:
            print(f"{ruta}: {e}", flush=True)
            if intento == 0:
                time.sleep(1)
    return (respaldo, "respaldo", fecha) if validar(respaldo) else (None, "sin_datos", None)


class NextData(HTMLParser):
    def __init__(self):
        super().__init__()
        self.activo = False
        self.fragmentos = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__":
            self.activo = True

    def handle_data(self, data):
        if self.activo:
            self.fragmentos.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.activo:
            self.activo = False


def liga_valida(d, i):
    return isinstance(d, dict) and isinstance(d.get("league"), dict) and d["league"].get("id") == i


def primera_verificada(d):
    """Huella de la tabla anual al cierre de 2026, no solo el nombre de la liga."""
    for grupo in d.get("tables_groups") or []:
        for tabla in grupo.get("tables") or []:
            if "anual" not in f"{grupo.get('name')} {tabla.get('name')}".lower():
                continue
            rows = (tabla.get("table") or {}).get("rows") or []
            if len(rows) != 30:
                continue
            r = rows[0]
            equipo = (r.get("entity") or {}).get("object") or {}
            for v in r.get("values") or []:
                if isinstance(v, dict) and str(v.get("key", "")).lower() == "points":
                    if "boca" in equipo.get("name", "").lower() and str(v.get("value")) == "63":
                        return True
    return False


def primera_web():
    """Fuente alternativa del mismo proveedor, si cambió el endpoint de la API."""
    try:
        req = urllib.request.Request("https://www.promiedos.com.ar/league/liga-profesional/hc", headers={"User-Agent": HEADERS["User-Agent"], "Accept": "text/html", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=18) as response:
            parser = NextData()
            parser.feed(response.read().decode("utf-8"))
        d = json.loads("".join(parser.fragmentos))["props"]["pageProps"]["data"]
        return d if liga_valida(d, "hc") else None
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("Primera: alternativa web no disponible:", e, flush=True)
        return None


def liga(i):
    d, origen, fecha = pedir(f"league/tables_and_fixtures/{i}", 0 if i == "hc" else 240, lambda x: liga_valida(x, i))
    if i == "hc" and dt.date.today().year == 2026 and (not d or not primera_verificada(d)):
        alternativo = primera_web()
        if alternativo and primera_verificada(alternativo):
            d, origen, fecha = alternativo, "web", ahora()
    if not d:
        print(f"Liga {i}: no hay datos", flush=True)
        return
    etapas = (d.get("games") or {}).get("filters") or []
    actual = next((n for n, e in enumerate(etapas) if e.get("selected")), -9)
    for n, e in enumerate(etapas):
        key = e.get("key")
        if not key or key == "latest":
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(key)):
            print(f"Liga {i}: clave no reconocida {key}", flush=True)
            continue
        copa = re.search(r"avos|octavos|cuartos|semi|final|tercer", e.get("name", ""), re.I)
        r, estado, _ = pedir(f"league/games/{i}/{key}", 240 if copa or abs(n - actual) <= 1 else 21600, lambda x: isinstance(x, dict) and isinstance(x.get("games"), list))
        if r is not None:
            e["games"] = r["games"]
        else:
            e.setdefault("games", [])
        if estado in ("respaldo", "sin_datos"):
            e["_cacheado"] = True
    d["_zafut"] = {"origen": origen, "descargado": fecha, "cacheado": origen == "respaldo"}
    escribir(SITE / "liga" / f"{i}.json", d)


def ids_ligas():
    # Se conserva el menú original de index.html como única fuente de IDs.
    bloque = (ROOT / "index.html").read_text(encoding="utf-8").split("const PAISES={", 1)[1].split("};", 1)[0]
    return list(dict.fromkeys(re.findall(r':([a-z]+)[,"]', bloque)))


def main():
    CACHE.mkdir(exist_ok=True)
    (SITE / "liga").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "index.html", SITE / "index.html")
    shutil.copytree(ROOT / "datos", SITE / "datos", dirs_exist_ok=True)
    dias, estados, fechas = {}, {}, []
    for clave, ruta in (("ayer", "yesterday"), ("hoy", "today"), ("mañana", "tomorrow")):
        r, estado, fecha = pedir("games/" + ruta, validar=lambda x: isinstance(x, dict) and isinstance(x.get("leagues"), list))
        # La caché de partidos diarios de otro día no es válida para hoy.
        if estado == "respaldo" and fecha:
            zona = dt.timezone(dt.timedelta(hours=-3))
            try:
                if dt.datetime.fromisoformat(fecha).astimezone(zona).date() != dt.datetime.now(zona).date():
                    r, estado = None, "sin_datos"
            except ValueError:
                r, estado = None, "sin_datos"
        dias[clave] = [l for l in (r or {}).get("leagues", []) if l.get("id") not in FUERA_ID and not FUERA.search(l.get("name", ""))]
        estados[clave] = estado
        if r is not None and fecha:
            fechas.append(fecha)
    escribir(SITE / "data.json", {"actualizado": min(fechas) if fechas else None, "dias": dias, "estados": estados})
    with ThreadPoolExecutor(4) as grupo:
        list(grupo.map(liga, ids_ligas()))


if __name__ == "__main__":
    main()
