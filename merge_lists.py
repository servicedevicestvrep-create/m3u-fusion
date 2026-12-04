#!/usr/bin/env python3
"""Une las listas de sources.txt en 2 archivos, SIN convertir formatos (no se pierde DRM, headers ni tokens):
   canales.m3u  <- entradas de las listas M3U/M3U8, tal cual
   canales.json <- canales de las listas JSON/.w3u, tal cual (en un solo arreglo)
Quita repetidos por URL. Si una lista falla, usa su última copia buena (cache/). Si el resultado se
encoge a menos de la mitad que el anterior, NO sobrescribe nada (protege contra una lista rota)."""
import hashlib, json, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
CACHE = ROOT / "cache"
UA = "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
URL_KEYS = ("url", "uri", "link", "stream", "stream_url", "streamUrl", "src", "source", "manifest", "manifest_url", "mpd")
GROUP_KEYS = ("group", "group_title", "group-title", "category", "genre")
CONT_KEYS = ("groups", "stations", "channels", "items")
EPG_KEYS = ("epg", "epg_url", "epgUrl", "url-tvg", "x-tvg-url", "tvg-url")
SCHEMES = ("http://", "https://", "rtmp://", "rtmps://", "rtsp://", "udp://", "rtp://")


def fetch(url):
    """Descarga; si falla usa la última copia buena. Devuelve (texto, ok)."""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:12] + ".txt")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=40) as r:
            txt = r.read().decode("utf-8", errors="replace")
        if len(txt.strip()) < 20:
            raise ValueError("respuesta vacía")
        f.write_text(txt, encoding="utf-8")
        return txt, True
    except Exception as e:
        print(f"  ! {url}: {e}")
        if f.exists():
            print("    usando la última copia buena")
            return f.read_text(encoding="utf-8"), False
        return "", False


def parse_m3u(txt):
    """Devuelve (entradas, epg). Cada entrada = lista de líneas (#EXTINF, #EXTVLCOPT, #KODIPROP..., URL)."""
    entries, epg, cur = [], [], []
    for raw in txt.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith("#EXTM3U"):
            m = re.search(r'(?:url-tvg|x-tvg-url|tvg-url)="([^"]+)"', line, re.I)
            if m:
                epg += [u.strip() for u in m.group(1).split(",") if u.strip()]
        elif line.startswith("#"):
            cur.append(line)
        else:
            if cur and any(l.upper().startswith("#EXTINF") for l in cur):
                entries.append(cur + [line])
            cur = []
    return entries, epg


def walk(node, group, out):
    """Aplana grupos anidados; cada canal conserva TODOS sus campos. Pone 'group' del contenedor si no trae."""
    if isinstance(node, list):
        for x in node:
            walk(x, group, out)
    elif isinstance(node, dict):
        if any(isinstance(node.get(k), str) and node[k].strip().lower().startswith(SCHEMES) for k in URL_KEYS):
            st = dict(node)
            if group and not any(st.get(k) for k in GROUP_KEYS):
                st["group"] = group
            out.append(st)
            return
        nm = str(node.get("name") or node.get("title") or "").strip()
        g = nm if nm and any(isinstance(node.get(k), list) for k in CONT_KEYS) else group
        for v in node.values():
            if isinstance(v, (list, dict)):
                walk(v, g, out)


def parse_json(txt):
    data = json.loads(txt.strip().lstrip("\ufeff"))
    out, epg = [], []
    if isinstance(data, dict):
        for k in EPG_KEYS:
            v = data.get(k)
            if isinstance(v, str) and v.strip().startswith("http"):
                epg += [u.strip() for u in v.split(",") if u.strip()]
    walk(data, "", out)
    return out, epg


def st_url(st):
    for k in URL_KEYS:
        v = st.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def count_prev():
    n = 0
    p = ROOT / "canales.m3u"
    if p.exists():
        n += p.read_text(encoding="utf-8").count("#EXTINF")
    p = ROOT / "canales.json"
    if p.exists():
        try:
            n += len(json.loads(p.read_text(encoding="utf-8")).get("stations", []))
        except Exception:
            pass
    return n


def main():
    urls = [l.strip() for l in (ROOT / "sources.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    m3u, js, epg_m, epg_j = [], [], [], []
    seen_m, seen_j = set(), set()
    for u in urls:
        print("->", u)
        txt, _ = fetch(u)
        if not txt:
            continue
        try:
            if txt.lstrip("\ufeff \r\n\t")[:1] in "[{":
                chs, e = parse_json(txt)
                epg_j += e
                for st in chs:
                    k = st_url(st)
                    if k and k not in seen_j:
                        seen_j.add(k); js.append(st)
                print(f"   JSON: {len(chs)} canales")
            else:
                ents, e = parse_m3u(txt)
                epg_m += e
                for en in ents:
                    k = en[-1]
                    if k not in seen_m:
                        seen_m.add(k); m3u.append(en)
                print(f"   M3U: {len(ents)} canales")
        except Exception as ex:
            print(f"   ! no se pudo leer: {ex}")
    total = len(m3u) + len(js)
    prev = count_prev()
    print(f"Total: {total} (antes: {prev})")
    if total == 0 or (prev and total < prev * 0.5):
        print("Resultado sospechosamente pequeño: NO se sobrescribe nada.")
        return 1
    dedup = lambda xs: list(dict.fromkeys(xs))
    head = "#EXTM3U" + (' url-tvg="%s"' % ",".join(dedup(epg_m)) if epg_m else "")
    (ROOT / "canales.m3u").write_text(head + "\n" + "\n".join("\n".join(e) for e in m3u) + "\n", encoding="utf-8")
    doc = {"name": "Fusión", "stations": js}
    for k, u in zip(EPG_KEYS, dedup(epg_j)):
        doc[k] = u
    (ROOT / "canales.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
          
