#!/usr/bin/env python3
"""Limpieza del repositorio de fusión: borra de canales.m3u y canales.json las URLs listadas en confirmados.txt.

 - confirmados.txt: una URL por línea (la genera el Probador de canales de la app).
 - canales.m3u: se borra el bloque completo del canal (#EXTINF + líneas #EXTVLCOPT/#EXTGRP + la URL).
 - canales.json: se borra cualquier objeto de una lista que tenga esa URL en alguno de sus campos de texto
   (sirve para listas tipo w3u: {"groups":[{"stations":[{"url":...}]}]}, o una lista simple de canales).
 - Lo borrado se guarda en descartados.m3u y descartados.json (por si quieres recuperar algo).
 - Las URLs se anotan en excluidos.txt: merge_lists.py las ignora, así la fusión automática no las vuelve a traer.
 - Al terminar se elimina confirmados.txt para no repetir la limpieza.
No prueba ningún enlace ni toca nada que no esté en confirmados.txt.
"""
import json
import os
import sys

# Acepta el archivo con cualquiera de los dos nombres (el de la app se llama confirmados_fusion.txt)
CONFS = ['confirmados.txt', 'confirmados_fusion.txt']
M3U, JSN = 'canales.m3u', 'canales.json'


def leer(path):
    with open(path, encoding='utf-8-sig') as f:
        return f.read()


def limpiar_m3u(texto, conf, borradas):
    """Un canal = todas las líneas # que van antes de su URL (#EXTINF, #EXTVLCOPT, #KODIPROP...) + la línea de la URL.
    Es la misma regla con la que merge_lists.py arma canales.m3u, así no se separan las propiedades DRM de su canal."""
    salida, pendiente, descartado = [], [], []
    for ln in texto.split('\n'):
        s = ln.strip()
        if s.upper().startswith('#EXTM3U'):
            salida.append(ln)
        elif not s:
            if not pendiente:
                salida.append(ln)
        elif s.startswith('#'):
            pendiente.append(ln)
        else:  # línea de URL: cierra el canal
            bloque = pendiente + [ln]
            pendiente = []
            if s in conf and any(l.strip().upper().startswith('#EXTINF') for l in bloque):
                borradas.add(s)
                descartado.extend(bloque)
            else:
                salida.extend(bloque)
    salida.extend(pendiente)
    return '\n'.join(salida), descartado


def _coincide(d, conf):
    """El objeto tiene una URL confirmada en un campo de texto (o en una lista de textos) suyo."""
    for v in d.values():
        if isinstance(v, str) and v.strip() in conf:
            return v.strip()
        if isinstance(v, list):
            for x in v:
                if isinstance(x, str) and x.strip() in conf:
                    return x.strip()
    return None


def limpiar_json(nodo, conf, borradas, descartado):
    if isinstance(nodo, list):
        nuevo = []
        for x in nodo:
            if isinstance(x, dict):
                u = _coincide(x, conf)
                if u:
                    borradas.add(u)
                    descartado.append(x)
                    continue
            nuevo.append(limpiar_json(x, conf, borradas, descartado))
        return nuevo
    if isinstance(nodo, dict):
        return {k: limpiar_json(v, conf, borradas, descartado) for k, v in nodo.items()}
    return nodo


def main():
    presentes = [c for c in CONFS if os.path.exists(c)]
    if not presentes:
        print('No hay confirmados.txt ni confirmados_fusion.txt: nada que hacer.')
        return 0
    conf = set()
    for c in presentes:
        conf |= {l.strip() for l in leer(c).splitlines() if l.strip() and not l.startswith('#')}
    print(f'URLs a eliminar: {len(conf)}')
    borradas = set()

    if os.path.exists(M3U):
        nuevo, desc = limpiar_m3u(leer(M3U), conf, borradas)
        if desc:
            with open(M3U, 'w', encoding='utf-8', newline='\n') as f:
                f.write(nuevo)
            with open('descartados.m3u', 'a', encoding='utf-8', newline='\n') as f:
                f.write('\n'.join(desc) + '\n')
        print(f'{M3U}: {sum(1 for l in desc if l.strip().startswith("#EXTINF"))} canales eliminados')

    if os.path.exists(JSN):
        crudo = leer(JSN)
        desc = []
        nuevo = limpiar_json(json.loads(crudo), conf, borradas, desc)
        if desc:
            con_sangria = '\n' in crudo.strip()
            with open(JSN, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(nuevo, f, ensure_ascii=False, indent=1 if con_sangria else None,
                          separators=None if con_sangria else (',', ':'))
                f.write('\n')
            previos = []
            if os.path.exists('descartados.json'):
                try:
                    previos = json.loads(leer('descartados.json'))
                except Exception:
                    previos = []
            with open('descartados.json', 'w', encoding='utf-8', newline='\n') as f:
                json.dump(previos + desc, f, ensure_ascii=False, indent=2)
                f.write('\n')
        print(f'{JSN}: {len(desc)} canales eliminados')

    faltan = conf - borradas
    print(f'Eliminadas {len(borradas)} de {len(conf)} URLs.' + (f' No se encontraron {len(faltan)} (ya no estaban).' if faltan else ''))
    # Lista de exclusión permanente: merge_lists.py la lee para que la fusión automática no vuelva a traer estos canales
    if borradas or conf:
        previas = set(leer('excluidos.txt').split()) if os.path.exists('excluidos.txt') else set()
        with open('excluidos.txt', 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(sorted(previas | conf)) + '\n')
    for c in presentes:
        os.remove(c)  # para no repetir la limpieza
    return 0


if __name__ == '__main__':
    sys.exit(main())
