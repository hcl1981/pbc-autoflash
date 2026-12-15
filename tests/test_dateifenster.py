#!/usr/bin/env python3
"""Prüft das Unterbinden der Dateifenster mit nachgestellten Systembefehlen und Registry.

Rührt weder die echten Einstellungen noch angesteckte Geräte an.
"""
import json, os, sys, tempfile, types

tmp = tempfile.TemporaryDirectory()
os.environ['XDG_CACHE_HOME'] = os.environ['LOCALAPPDATA'] = tmp.name
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import autoflash as A

welt, reg, gesperrt = {}, {}, set()
C, G, M = A.Fensterruhe.SCHEMATA


def befehl(*t):
    was = t[2] if t[0] == 'gsettings' else 'xfce'
    if was not in welt:
        return None
    if t[1] == 'set' or '-s' in t:
        if was in gesperrt:
            return None
        welt[was] = t[-1]
        return ''
    return welt[was]


A.Fensterruhe._befehl = staticmethod(befehl)


class Key:
    def __enter__(self): return self
    def __exit__(self, *a): pass


def query(k, n):
    if n not in reg:
        raise FileNotFoundError(n)
    return reg[n], 4


sys.modules['winreg'] = types.SimpleNamespace(
    HKEY_CURRENT_USER=1, REG_DWORD=4, OpenKey=lambda *a: Key(), CreateKey=lambda *a: Key(),
    QueryValueEx=query, SetValueEx=lambda k, n, r, t, w: reg.__setitem__(n, w),
    DeleteValue=lambda k, n: reg.pop(n))
fehler = 0


def pruefe(was, ok):
    global fehler
    print('ok    ' if ok else 'FEHLER', was)
    fehler += not ok


for name, start in (('Cinnamon mit GNOME-Schema', {C: 'true', G: 'true'}), ('GNOME', {G: 'true'}),
                    ('MATE', {M: 'true'}), ('Xfce', {'xfce': 'true'}), ('ohne solche Einstellung', {}),
                    ('teils schon abgeschaltet', {C: 'false', G: 'true'})):
    welt.clear()
    welt.update(start)
    r = A.Fensterruhe()
    r.an()
    still = all(v == 'false' for v in welt.values())
    r.aus()
    pruefe(name, still and welt == start and not os.path.exists(r.datei))

welt.clear(); welt.update({G: 'true', 'xfce': 'true'})
r = A.Fensterruhe()
r.an()
d = json.load(open(r.datei)); d['pid'] = 2 ** 30; json.dump(d, open(r.datei, 'w')); r.umgestellt = False
A.Fensterruhe()
pruefe('nach einem Absturz beim nächsten Start zurück', welt == {G: 'true', 'xfce': 'true'})

r = A.Fensterruhe()
r.an()
A.Fensterruhe()
pruefe('ein zweites Autoflash stellt nichts zurück', welt[G] == 'false')
gesperrt.add(G)
r.aus()
offen = os.path.exists(r.datei) and welt['xfce'] == 'true'
gesperrt.clear()
r.aus()
pruefe('misslungenes Zurückstellen wird nachgeholt', offen and welt[G] == 'true' and not os.path.exists(r.datei))

A.WINDOWS = True
for name, start in (('Windows, nie eingestellt', {}), ('Windows, Wiedergabe an', {'DisableAutoplay': 0}),
                    ('Windows, schon abgeschaltet', {'DisableAutoplay': 1})):
    reg.clear(); reg.update(start)
    r = A.Fensterruhe()
    r.an()
    still = reg.get('DisableAutoplay') == 1
    r.aus()
    pruefe(name, still and reg == start)
print('ALLES OK' if not fehler else '%d FEHLER' % fehler)
sys.exit(bool(fehler))
