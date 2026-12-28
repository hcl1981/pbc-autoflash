#!/usr/bin/env python3
"""Prüft den Ablauf von PBC+ Autoflash mit nachgestellten Geräten (nur Linux, ohne Hardware).

    python3 tests/test_ablauf.py

Bootlaufwerke und Ports sind erfunden, die MicroPython-REPL läuft auf einem Pseudoterminal.
"""
import os, pty, struct, sys, threading, time, tty

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import autoflash as A

PBC = 'PicoBoy Color Plus with RP2350'
SUMME = '0123456789abcdef'
MARKE = 'PBC-WERK:1.1:' + SUMME


def uf2(name, inhalt):
    inhalt = inhalt.ljust(256, b'\0')
    return name, struct.pack('<8I', 0x0A324655, 0x9E5D5157, 0x2000, 0x10000000, 256, 0, 1, 0xe48bff59) \
        + inhalt + b'\0' * 220 + struct.pack('<I', 0x0AB16F30)


WERK = uf2('werks-firmware_1_1.uf2', b'MicroPython ' + MARKE.encode() + b'\n')
PUR = uf2('micropython-PBC_PLUS.uf2', b'MicroPython')
SPIEL = uf2('pico-playground.uf2', b'C-Firmware')

welt = {'lw': [], 'ports': {}}
geschrieben, nach, dauer = [], {}, [0]
gleichzeitig = [0, 0]           # jetzt, höchstens
echte_bootlaufwerke = A.bootlaufwerke
A.bootlaufwerke = lambda log=None: list(welt['lw'])
A.ports = lambda: dict(welt['ports'])


def kopie(firmware, lw, fortschritt=None):
    geschrieben.append(lw)
    n = len(geschrieben)
    gleichzeitig[0] += 1
    gleichzeitig[1] = max(gleichzeitig)
    time.sleep(dauer[0])
    gleichzeitig[0] -= 1
    if lw == 'KAPUTT':
        raise OSError('Laufwerk weg')
    nach.get(n, lambda: welt.update(lw=[x for x in welt['lw'] if x != lw]))()


echtes_kopieren = A.uf2_kopieren
A.uf2_kopieren = kopie


def geraet(marke='', summe='?', name=PBC, pbc='ja'):
    """Falsche REPL; gibt (port, zustand) zurück, zustand['boot'] nach machine.bootloader()."""
    m, s = pty.openpty()
    tty.setraw(s)
    z = {'boot': False}

    def lauf():
        buf, roh = b'', False
        while True:
            try:
                buf += os.read(m, 4096)
            except OSError:
                return
            if not roh and b'\x03' in buf:
                os.write(m, b'\r\n>>> ')
                buf = buf.replace(b'\x03', b'').replace(b'\r', b'')
            if not roh and b'\x01' in buf:
                roh, buf = True, buf.split(b'\x01', 1)[1]
                os.write(m, b'raw REPL; CTRL-B to exit\r\n>')
            if roh and b'\x04' in buf:
                buf = buf.split(b'\x04', 1)[1]
                os.write(m, ('OK<<%s|%s|%s|%s>>\r\n\x04\x04>' % (name, pbc, marke, summe)).encode())
            if roh and b'\x02' in buf:
                roh, buf = False, buf.split(b'\x02', 1)[1]
                os.write(m, b'\r\n>>> ')
            if not roh and b'machine.bootloader()' in buf:
                z['boot'] = True
                return
    threading.Thread(target=lauf, daemon=True).start()
    return os.ttyname(s), z


def boot(z):
    for _ in range(20):
        if z['boot']:
            return True
        time.sleep(0.05)
    return False


def neu(firmware, immer=False):
    geschrieben.clear()
    nach.clear()
    welt.update(lw=[], ports={})
    dauer[0] = 0
    gleichzeitig[:] = [0, 0]
    return Flasher(firmware, lambda s: None, immer=immer)


class Flasher(A.Flasher):
    def schritt(self, warten=True):
        super().schritt()
        ende = time.time() + 15
        while warten and self.laufend and time.time() < ende:
            time.sleep(0.02)


fehler = 0


def pruefe(was, ok):
    global fehler
    print('ok    ' if ok else 'FEHLER', was)
    fehler += not ok


# ---- ein Gerät
for firmware, marke, summe, soll, was in (
        (WERK, MARKE, SUMME, False, 'Auslieferungszustand bleibt'),
        (WERK, MARKE, 'f' * 16, True, 'veränderte Dateien: wird umgeschaltet'),
        (WERK, 'PBC-WERK:1.0:' + SUMME, SUMME, True, 'ältere Fassung: wird umgeschaltet'),
        (SPIEL, MARKE, SUMME, True, 'andere Firmware gewählt: wird umgeschaltet')):
    fl = neu(firmware)
    p, z = geraet(marke, summe)
    welt['ports'] = {p: (5, 'S')}
    fl.schritt()
    pruefe(was, boot(z) == soll)
fl = neu(WERK)
p, z = geraet(name='Raspberry Pi Pico2 with RP2350', pbc='nein')
welt['ports'] = {p: (5, 'S')}
fl.schritt()
pruefe('fremdes MicroPython-Board bleibt', not boot(z))

# ---- frisch bespielt und wieder da: kein zweites Mal
for firmware, immer, marke, summe, was in ((WERK, False, MARKE, SUMME, 'Werks-Firmware'),
                                          (WERK, True, MARKE, SUMME, 'Werks-Firmware mit --immer'),
                                          (PUR, False, '', '?', 'MicroPython pur')):
    fl = neu(firmware, immer)
    welt['lw'] = ['L1']
    fl.schritt()
    p, z = geraet(marke, summe)
    welt['ports'] = {p: (5, 'S')}
    fl.schritt()
    fl.schritt()
    pruefe('leeres Gerät wird nur einmal bespielt: ' + was, not boot(z) and geschrieben == ['L1'])

# ---- mehrere zugleich
fl = neu(WERK)
welt['lw'] = ['L1', 'L2', 'L3']
fl.schritt()
pruefe('drei im Bootmodus zugleich', sorted(geschrieben) == ['L1', 'L2', 'L3'] and fl.zaehler == 3)

fl = neu(WERK)
dauer[0] = 1
welt['lw'] = ['L1', 'L2', 'L3', 'L4']
t = time.time()
fl.schritt()
pruefe('vier werden parallel geschrieben', gleichzeitig[1] == 4 and time.time() - t < 3)

fl = neu(WERK)
dauer[0] = 1
welt['lw'] = ['L1', 'L2']
fl.schritt(warten=False)
fl.vergessen()                                      # angehalten und gleich wieder aktiviert
fl.schritt()
pruefe('Anhalten mitten im Schreiben: nichts doppelt', sorted(geschrieben) == ['L1', 'L2'])

fl = neu(WERK)
welt['lw'] = ['L1', 'KAPUTT', 'L3']
fl.schritt()
fl.schritt()
pruefe('ein Schreibfehler hält die anderen nicht auf', fl.zaehler == 2 and fl.fehler == 1 and len(geschrieben) == 3)

fl = neu(WERK)
dauer[0] = 1
welt['lw'] = ['L1']
fl.schritt(warten=False)
welt['lw'] = ['L1', 'L2']
fl.schritt(warten=False)
time.sleep(0.2)
pruefe('später angestecktes wartet nicht auf das erste', gleichzeitig[1] == 2)
fl.schritt()

fl = neu(WERK)
welt['lw'] = ['L1']
fl.schritt()
welt['lw'] = ['L1']                                 # nächstes Gerät, gleicher Laufwerksname
fl.schritt()
pruefe('nächstes Gerät unter demselben Laufwerksnamen', geschrieben == ['L1', 'L1'])

fl = neu(PUR)
zwei = [geraet() for _ in range(2)]
welt['ports'] = {p: (5, 'S%d' % i) for i, (p, z) in enumerate(zwei)}
fl.schritt()
ok = all(boot(z) for p, z in zwei)
welt['ports'] = {}
fl.schritt()
welt['lw'] = ['L2']                                 # das zweite meldet sich zuerst
fl.schritt()
p2, z2 = geraet()
welt.update(ports={p2: (5, 'S1')}, lw=['L1'])
fl.schritt()
p1, z1 = geraet()
welt['ports'][p1] = (5, 'S0')
fl.schritt()
pruefe('zwei umgeschaltete in anderer Reihenfolge: je einmal', ok and not boot(z1) and not boot(z2))

fl = neu(WERK)
viele = [geraet() for _ in range(4)]
welt['ports'] = {p: (5, 'S%d' % i) for i, (p, z) in enumerate(viele)}
fl.schritt()
pruefe('vier mit MicroPython zugleich', all(boot(z) for p, z in viele))

for firmware, was in ((WERK, 'Werks-Firmware'), (PUR, 'MicroPython pur'), (SPIEL, 'C-Firmware')):
    fl = neu(firmware)
    p, z = geraet()
    welt.update(lw=['L1'], ports={p: (5, 'S')})
    fl.schritt()
    fl.schritt()
    pruefe('eins im Bootmodus, eins mit MicroPython zugleich: ' + was, boot(z))

fl = neu(SPIEL)
welt['lw'] = ['L1']
fl.schritt()
p, z = geraet()
welt['ports'] = {p: (5, 'S')}
fl.schritt()
pruefe('MicroPython-Gerät kurz nach einer C-Firmware', boot(z))

# ---- Meldungen und Fortschritt
fl = neu(WERK)
ereignisse = []
fl.ereignis = lambda art, t='': ereignisse.append(art)
welt['lw'] = ['L1', 'L2', 'L3']
fl.schritt()
for i in range(3):
    p, z = geraet(MARKE, SUMME)
    welt['ports'][p] = (5, 'N%d' % i)
fl.schritt()
pruefe('drei leere: hinterher kein „Unverändert“', 'bleibt' not in ereignisse and fl.behalten == 0 and fl.zaehler == 3)
p, z = geraet(MARKE, SUMME)
welt['ports'][p] = (5, 'ALT')
fl.schritt()
pruefe('ein wirklich unverändertes wird weiter gemeldet', ereignisse[-1] == 'bleibt' and fl.behalten == 1)

import tempfile
with tempfile.TemporaryDirectory() as ordner:
    ablauf, fsync = [], os.fsync
    os.fsync = lambda fd: (ablauf.append('übertragen'), fsync(fd))
    daten = os.urandom(300000)
    echtes_kopieren(('x.uf2', daten), ordner, lambda a: ablauf.append(a))
    os.fsync = fsync
    anteile = ablauf[1::2]
    pruefe('Fortschritt erst nach der Übertragung jedes Stücks', ablauf[0::2] == ['übertragen'] * 5
           and anteile[0] < 0.25 and anteile[-1] == 1 and open(ordner + '/werk.uf2', 'rb').read() == daten)

# ---- Einhängen: dem Desktop den Vortritt lassen
import types
uhr, mounts, selbst = [100.0], {}, []


def lauf(befehl, **k):
    if befehl[0] == 'udisksctl':
        selbst.append(befehl[3])
        mounts[befehl[3]] = '/m/' + befehl[3][-1]
    return types.SimpleNamespace(stdout='/dev/a RP2350\n/dev/b RP2350\n/dev/c ANDERES\n/dev/d \n', returncode=0)


echt = A.subprocess, A.time, A._mounts, A._ist_bootlaufwerk
A.subprocess = types.SimpleNamespace(run=lauf, TimeoutExpired=A.subprocess.TimeoutExpired)
A.time = types.SimpleNamespace(time=lambda: uhr[0])
A._mounts = lambda: dict(mounts)
A._ist_bootlaufwerk = lambda p: True
erst = echte_bootlaufwerke()
uhr[0] += 1
mounts['/dev/a'] = '/m/a'                           # der Desktop hängt eines ein, das andere nicht
dann = echte_bootlaufwerke()
uhr[0] += 5
spaeter = echte_bootlaufwerke()
A.subprocess, A.time, A._mounts, A._ist_bootlaufwerk = echt
pruefe('Desktop hängt zuerst ein, Autoflash hilft nur nach',
       erst == [] and dann == ['/m/a'] and spaeter == ['/m/a', '/m/b'] and selbst == ['/dev/b'])

print('ALLES OK' if not fehler else '%d FEHLER' % fehler)
sys.exit(bool(fehler))
