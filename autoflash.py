#!/usr/bin/env python3
"""Setzt jeden PBC+, der am Rechner hängt oder angesteckt wird, auf eine gewählte Firmware.

    python3 autoflash.py                       Fenster mit Auswahl und Schalter
    python3 autoflash.py --konsole [--schul | --firmware=NAME] [datei.uf2]
                                                            ohne Fenster, bis Strg+C
    python3 autoflash.py --liste               alle Firmwares mit Erklärung
    python3 autoflash.py --einbetten [ziel.py]
                                    schreibt eine Fassung dieses Programms, die Werks-Firmware,
                                    Schul-Firmware und Flash-Nuke in sich trägt (für Rechner ohne Netz)

Windows und Linux. Braucht pyserial (pip install pyserial).

Zur Wahl stehen oben die Werks-Firmware (MicroPython, Startmenü, alle Spiele) und die
Schul-Firmware (dasselbe ohne Spiele), darunter die übrigen Firmwares für den PBC+ und ganz
unten Flash-Nuke, das den ganzen Speicher des Geräts löscht.

Woher sie kommen: Eine Firmware wird erst geholt, wenn sie gebraucht wird (beim Aktivieren),
und zwar die neueste Fassung von GitHub: Werks- und Schul-Firmware aus den Releases von
hcl1981/pbc-python-games, die anderen aus den dist-Ordnern von pbc-plus, pbc-sparkade und
pbc-08. Geladenes bleibt im Benutzerordner. Ohne Netz (oder mit --offline) wird die zuletzt
geladene Fassung genommen, sonst eine eingebaute, sonst eine Datei aus der Nähe des Repos.

Solange das Werkzeug aktiv ist:

* Ein PBC+ im Bootmodus (Laufwerk des RP2350; neue Geräte ohne Firmware landen von selbst
  dort, sonst BOOTSEL beim Einstecken halten) bekommt die UF2 und startet neu.
* Ein PBC+ mit MicroPython wird über USB angehalten, in den Bootmodus geschickt und dann
  bespielt. Vorher wird geprüft, dass es wirklich ein PBC+ ist.
* Ein Gerät, auf dem ein Arduino-Sketch läuft, wird ebenfalls umgeschaltet (Port kurz mit
  1200 Baud öffnen) und bespielt. Das trifft JEDES Board mit der USB-Kennung von
  Raspberry Pi, nicht nur den PBC+.
* C-Firmwares (PBCemu, SPARKADE, die Emulatoren, die Spiele) haben kein USB: dort hilft nur
  der BOOTSEL-Knopf.

Werks- und Schul-Firmware setzen Geräte auch zurück: Ein PBC+ mit MicroPython bleibt nur
dann, wie er ist, wenn er die gewählte Firmware in derselben Fassung hat UND sein Dateisystem
unverändert ist (Prüfsumme über alle Dateien; die Marke steht in werk.txt). Ist eine Datei
dazugekommen, geändert oder gelöscht, wird er neu bespielt. Mit --immer wird jedes Gerät
bespielt. Bei allen anderen Firmwares, im Bootmodus und bei Arduino-Sketchen lässt sich der
Stand nicht abfragen, dort wird immer geschrieben.

Ein Gerät wird je Einstecken einmal bespielt. Wer es abzieht und wieder ansteckt, bekommt
es erneut bespielt (außer es ist schon auf dem Stand). ACHTUNG: Werks- und Schul-Firmware
ersetzen das ganze Dateisystem des Geräts. Im Bootmodus lässt sich ein PBC+ nicht von einem
anderen RP2350-Board unterscheiden.
"""
import base64, glob, json, os, re, queue, subprocess, sys, threading, time, urllib.request, zlib

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None

HERE = os.path.dirname(os.path.abspath(__file__))
WINDOWS = os.name == 'nt'
VID_RPI = 0x2E8A
PID_MICROPYTHON = 0x0005
WARTEN_NACH_FLASH = 40          # s, in denen das bespielte Gerät wieder auftauchen darf
WARTEN_AUF_LAUFWERK = 20        # s zwischen Umschalten und Erscheinen des Laufwerks
API = 'https://api.github.com/repos/'
ARTEN = {'werk': ('Werks-Firmware', 'werks-firmware', 'WERK'),      # art: (Titel, Dateianfang, Marke)
         'schul': ('Schul-Firmware', 'schul-firmware', 'SCHUL')}
LOKAL = {'hcl1981/pbc-plus': 'pbc-plus', 'hcl1981/pbc-sparkade': 'sparkade', 'hcl1981/pbc-08': 'pico8'}
_PLUS, _ROMS = 'hcl1981/pbc-plus', ' Braucht ROMs: beim Einschalten A oder B halten, dann ist das Gerät ein USB-Laufwerk.'
_KEIN_USB = ' Hat kein USB: Zum nächsten Bespielen BOOTSEL beim Einstecken halten.'
# Reihenfolge wie in der Auswahl: (Schlüssel, Titel, Hinweis, Quelle).
# Quelle ('release', Dateianfang): neuester Release-Anhang in pbc-python-games;
#        ('datei', Repo, Pfad): Datei aus dem Hauptzweig des Repos.
KATALOG = [
    ('werk', 'Werks-Firmware (MicroPython mit allen Spielen)', 'MicroPython, Startmenü und alle Spiele, so wie der PBC+ ausgeliefert wird. '
     'Setzt das Gerät zurück: Alle Dateien darauf werden ersetzt.', ('release', 'werks-firmware')),
    ('schul', 'Schul-Firmware (MicroPython ohne Spiele)', 'MicroPython und das Startmenü, aber keine Spiele. '
     'Setzt das Gerät zurück: Alle Dateien darauf werden ersetzt.', ('release', 'schul-firmware')),
    ('micropython', 'MicroPython pur (ohne Startmenü)', 'Nur MicroPython, ohne Startmenü und ohne Dateien. Ein vorhandenes '
     'Dateisystem auf dem Gerät bleibt stehen, das Gerät wird also NICHT zurückgesetzt.',
     ('datei', _PLUS, 'dist/micropython-PBC_PLUS.uf2')),
    ('pbc08', 'PBC-08 (PICO-8-Player)', 'Spielt PICO-8-Cartridges ab. Die Cartridges müssen eigens aufs Gerät.',
     ('datei', 'hcl1981/pbc-08', 'dist/pbc08.uf2')),
    ('pbcemu', 'PBCemu (alle Emulatoren)', 'Alle Emulatoren mit Gerätewahl und Spieleliste '
     '(Atari, ZX Spectrum, C64, NES, Master System, Mega Drive, Game Boy Color und mehr).' + _ROMS,
     ('datei', _PLUS, 'dist/pbcemu.uf2')),
    ('sparkade', 'SPARKADE (16 Arcade-Spiele)', 'Die 16 Arcade-Spiele von sparkade.de als eine Firmware.' + _KEIN_USB,
     ('datei', 'hcl1981/pbc-sparkade', 'dist/sparkade.uf2')),
    ('jumpnbump', "Jump 'n Bump (Hasenduell für 2 Geräte)", 'Zwei Hasen springen sich gegenseitig auf den Kopf. Braucht zwei PBC+ und ein USB-C-Kabel dazwischen.' + _KEIN_USB,
     ('datei', _PLUS, 'dist/jumpnbump.uf2')),
    ('i2collection', 'i2collection (Zweispieler-Sammlung)', 'Zweispieler-Spiele über USB-C: Tron, Pong, Duell, '
     'Artillerie, Bomber, Schach, Vier gewinnt, Käsekästchen.' + _KEIN_USB, ('datei', _PLUS, 'dist/i2collection.uf2')),
    ('rushtown', 'Rushtown (Stadt-Actionspiel)', 'Eine Inselstadt von oben, zu Fuß oder im Auto, mit Verkehr, Aufträgen und Polizei.'
     + _KEIN_USB, ('datei', _PLUS, 'dist/rushtown.uf2')),
    ('micropolis', 'Micropolis (Stadtsimulation)', 'Stadtsimulation, der quelloffene Kern von SimCity 1.' + _KEIN_USB,
     ('datei', _PLUS, 'dist/micropolis.uf2')),
    ('tyrian', 'Tyrian (Weltraum-Shooter)', 'OpenTyrian mit Spieldaten in einer Datei (19 MB, das Schreiben dauert).' + _KEIN_USB,
     ('datei', _PLUS, 'dist/tyrian-komplett.uf2')),
    ('stransball2', 'Super Transball 2 (Geschicklichkeit)', 'Kugel mit dem Traktorstrahl greifen und aus dem Level fliegen.' + _KEIN_USB,
     ('datei', _PLUS, 'dist/stransball2.uf2')),
    ('noiz2sa', 'Noiz2sa (Arcade-Shooter)', 'Abstraktes Ballerspiel von Kenta Cho: den Kugeln ausweichen, Sterne sammeln, Wertung steigern.' + _KEIN_USB, ('datei', _PLUS, 'dist/noiz2sa.uf2')),
    ('spout', 'Spout (Höhlenflug)', 'Höhlenflug: Der Sandstrahl treibt an und zerstört den Fels.' + _KEIN_USB,
     ('datei', _PLUS, 'dist/spout.uf2')),
    ('nuke', 'Flash-Nuke (alles löschen)', 'ACHTUNG: Löscht den GANZEN Speicher des Geräts: Firmware, Dateien, ROMs, '
     'Spielstände. Danach ist der PBC+ leer und startet nichts mehr, bis eine Firmware aufgespielt wird. Gedacht, um '
     'Reste loszuwerden, die beim normalen Bespielen stehen bleiben. Dauert etwa eine Minute, das Display zeigt den '
     'Fortschritt. Ein geleertes Gerät meldet sich beim nächsten Einstecken im Bootmodus und würde dann erneut geleert.',
     ('datei', _PLUS, 'dist/flashnuke.uf2')),
]
TITEL = {k[0]: k[1] for k in KATALOG}
EINGEBAUT = {}                  # schlüssel -> (name, base64 von zlib), gesetzt von --einbetten


def uf2_laden(pfad):
    """Liest eine UF2 und gibt (name, bytes) zurück."""
    with open(pfad, 'rb') as f:
        daten = f.read()
    if daten[:8] != b'UF2\n\x57\x51\x5d\x9e' or len(daten) % 512:
        raise ValueError('%s ist keine UF2-Datei' % pfad)
    return os.path.basename(pfad), daten


def _uf2_pruefen(daten, name):
    if daten[:8] != b'UF2\n\x57\x51\x5d\x9e' or len(daten) % 512:
        raise ValueError('%s ist keine UF2-Datei' % name)


def _ablage():
    basis = os.environ.get('LOCALAPPDATA') if WINDOWS else \
        os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
    return os.path.join(basis or os.path.expanduser('~'), 'pbc-autoflash')


def _json(url):
    anfrage = urllib.request.Request(url, headers={'User-Agent': 'pbc-autoflash',
                                                   'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(anfrage, timeout=10) as r:
        return json.load(r)


def firmware_von_github(key, log=lambda s: None, fortschritt=lambda a: None):
    """Neueste Fassung von GitHub: (name, bytes) oder None. Geladenes bleibt im Benutzerordner."""
    quelle = next(k[3] for k in KATALOG if k[0] == key)
    try:
        if quelle[0] == 'release':
            fund = None
            for rel in _json(API + 'hcl1981/pbc-python-games/releases?per_page=30'):    # neueste zuerst
                if rel.get('draft') or rel.get('prerelease'):
                    continue
                for a in rel.get('assets', []):
                    n = os.path.basename(a['name'])
                    if n.startswith(quelle[1]) and n.endswith('.uf2'):
                        fund = (n, str(a.get('id', 0)), a['size'], a['browser_download_url'], rel.get('tag_name', '?'))
                        break
                if fund:
                    break
            if not fund:
                log('Auf GitHub ist keine %s veröffentlicht.' % TITEL[key])
                return None
        else:
            a = _json(API + '%s/contents/%s' % (quelle[1], quelle[2]))
            fund = (os.path.basename(a['name']), a['sha'][:12], a['size'], a['download_url'], quelle[1].split('/')[1])
        name, kennung, groesse, url, woher = fund
        ablage = os.path.join(_ablage(), '%s_%s' % (kennung, name))      # geänderte Dateien neu laden
        if os.path.exists(ablage) and os.path.getsize(ablage) == groesse:
            with open(ablage, 'rb') as f:
                daten = f.read()
        else:
            log('Lade %s von GitHub (%.1f MB) …' % (name, groesse / 1e6))
            anfrage = urllib.request.Request(url, headers={'User-Agent': 'pbc-autoflash'})
            teile, da = [], 0
            with urllib.request.urlopen(anfrage, timeout=60) as r:
                while True:
                    t = r.read(262144)
                    if not t:
                        break
                    teile.append(t)
                    da += len(t)
                    fortschritt(da / groesse)
            daten = b''.join(teile)
            if len(daten) != groesse:
                raise ValueError('%s unvollständig geladen' % name)
            _uf2_pruefen(daten, name)
            os.makedirs(_ablage(), exist_ok=True)
            for alt in glob.glob(os.path.join(_ablage(), '*_' + name)):    # ältere Fassungen wegräumen
                os.remove(alt)
            with open(ablage + '.neu', 'wb') as f:
                f.write(daten)
            os.replace(ablage + '.neu', ablage)
        _uf2_pruefen(daten, name)
        return '%s (GitHub, %s)' % (name, woher), daten
    except Exception as e:                                  # Netz, GitHub, Platte: alles kein Beinbruch
        log('GitHub nicht erreichbar (%s).' % e)
    return None


def fassung(uf2):
    """Marke einer Firmware (name, bytes), z. B. 'PBC-WERK:1.1:<Prüfsumme>': aus dem Dateisystem, sonst aus dem Namen."""
    if not uf2:
        return None
    d = uf2[1]
    nutz = b''.join(d[i + 32:i + 288] for i in range(0, len(d), 512))
    m = re.search(rb'PBC-(?:WERK|SCHUL):[0-9A-Za-z.]+(?::[0-9a-f]{16})?(?=\n)', nutz)
    if m:
        return m.group(0).decode()
    m = re.search(r'(\d+(?:[._]\d+)+)\.uf2', uf2[0])
    art = 'schul' if uf2[0].startswith(ARTEN['schul'][1]) else 'werk'
    return 'PBC-%s:%s' % (ARTEN[art][2], m.group(1).replace('_', '.')) if m else None


def art_von(uf2):
    return 'schul' if (fassung(uf2) or '').startswith('PBC-SCHUL') else 'werk'


def firmware_ohne_netz(key, log=lambda s: None):
    """Zuletzt geladene, sonst eingebaute, sonst eine Datei aus der Nähe: (name, bytes) oder None."""
    quelle = next(k[3] for k in KATALOG if k[0] == key)
    muster = quelle[1] + '*.uf2' if quelle[0] == 'release' else os.path.basename(quelle[2])
    kandidaten = glob.glob(os.path.join(_ablage(), '*_' + muster))
    if not kandidaten and key in EINGEBAUT:
        return EINGEBAUT[key][0] + ' (eingebaut)', zlib.decompress(base64.b64decode(EINGEBAUT[key][1]))
    if not kandidaten:
        if quelle[0] == 'release':
            for ordner in (os.getcwd(), HERE, os.path.join(HERE, '..')):
                kandidaten += glob.glob(os.path.join(ordner, muster))
        else:
            kandidaten = glob.glob(os.path.join(HERE, '..', LOKAL[quelle[1]], quelle[2]))
    if kandidaten:
        try:
            pfad = max(kandidaten, key=os.path.getmtime)
            name, daten = uf2_laden(pfad)
            ort = 'zuletzt geladen' if os.path.dirname(pfad) == _ablage() else 'lokal'
            return '%s (%s)' % (name.split('_', 1)[1] if ort == 'zuletzt geladen' else name, ort), daten
        except (OSError, ValueError) as e:
            log(str(e))
    return None


def firmware_holen(key, online, log=lambda s: None, fortschritt=lambda a: None):
    """Die aktuelle Fassung: von GitHub, wenn es geht, sonst was da ist."""
    return (firmware_von_github(key, log, fortschritt) if online else None) or firmware_ohne_netz(key, log)


def einbetten(schluessel, ziel):
    with open(os.path.abspath(__file__), encoding='utf-8') as f:
        quelle = f.read()
    marke = '\nif __name__ == ' + "'__main__':"
    kopf, fuss = quelle.rsplit(marke, 1)
    kopf = kopf.split('\n# ---- eingebaute Firmware')[0]         # eine ältere Einbettung ersetzen
    teil = '\n# ---- eingebaute Firmware\n'
    for key in schluessel:
        uf2 = firmware_holen(key, True, print)
        if not uf2:
            raise SystemExit('%s nicht gefunden' % TITEL[key])
        b64 = base64.b64encode(zlib.compress(uf2[1], 9)).decode()
        zeilen = '\n'.join(b64[i:i + 100] for i in range(0, len(b64), 100))
        teil += 'EINGEBAUT[%r] = (%r, \'\'\'\n%s\n\'\'\')\n' % (key, uf2[0].split(' (')[0], zeilen)
        print('  enthält %s: %s (%d Bytes)' % (TITEL[key], uf2[0], len(uf2[1])))
    os.makedirs(os.path.dirname(os.path.abspath(ziel)), exist_ok=True)
    with open(ziel, 'w', encoding='utf-8', newline='\n') as f:
        f.write(kopf + teil + marke + fuss)
    print('%s: %d Bytes' % (ziel, os.path.getsize(ziel)))


# ---------------------------------------------------------------- Laufwerke im Bootmodus

def _ist_bootlaufwerk(pfad):
    try:
        with open(os.path.join(pfad, 'INFO_UF2.TXT'), 'r', errors='replace') as f:
            return 'RP2350' in f.read(512)
    except OSError:
        return False


def _mounts():
    aus = {}
    try:
        with open('/proc/mounts') as f:
            for z in f:
                t = z.split()
                if len(t) > 2 and t[2] in ('vfat', 'msdos'):
                    aus[os.path.realpath(t[0])] = t[1].encode().decode('unicode_escape')
    except OSError:
        pass
    return aus


def bootlaufwerke(log=lambda s: None):
    """Liste der Wurzelordner aller RP2350-Bootlaufwerke."""
    if WINDOWS:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetErrorMode(1)                                   # keine „Kein Datenträger“-Fenster
        maske = k.GetLogicalDrives()
        aus = []
        for i in range(2, 26):
            w = '%c:\\' % (65 + i)
            if maske >> i & 1 and k.GetDriveTypeW(w) == 2 and _ist_bootlaufwerk(w):
                aus.append(w)
        return aus
    m = _mounts()
    for teil in glob.glob('/dev/disk/by-label/RP2350*') + glob.glob('/dev/disk/by-label/RPI-RP2*'):
        geraet = os.path.realpath(teil)
        if geraet not in m:                                 # nicht von selbst eingehängt
            try:
                subprocess.run(['udisksctl', 'mount', '-b', geraet, '--no-user-interaction'],
                               capture_output=True, timeout=15)
            except (OSError, subprocess.TimeoutExpired) as e:
                log('Kann %s nicht einhängen: %s' % (geraet, e))
            m = _mounts()
    return [p for p in m.values() if _ist_bootlaufwerk(p)]


def uf2_kopieren(uf2, laufwerk, fortschritt=lambda anteil: None):
    daten = uf2[1]
    ziel = os.path.join(laufwerk, 'werk.uf2')
    geschrieben = 0
    try:
        with open(ziel, 'wb', buffering=0) as f:
            while geschrieben < len(daten):
                geschrieben += f.write(daten[geschrieben:geschrieben + 65536])
                fortschritt(geschrieben / len(daten))
            os.fsync(f.fileno())
    except OSError:
        # Der RP2350 startet neu, sobald der letzte Block da ist; das Laufwerk
        # verschwindet dann mitten im Abschluss. Ein Fehler ist es nur davor.
        if geschrieben < len(daten):
            raise


# ---------------------------------------------------------------- Geräte mit laufender Firmware

def ports():
    """Serielle Ports von Raspberry-Pi-Geräten: {name: (pid, seriennummer)}."""
    if serial is None:
        return {}
    return {p.device: (p.pid, p.serial_number or '') for p in list_ports.comports()
            if p.vid == VID_RPI}


def _bis(s, marke, sek):
    ende, buf = time.time() + sek, b''
    while time.time() < ende:
        buf += s.read(256)
        if marke in buf:
            return buf
    return None


# Läuft auf dem Gerät: Name, Modul pbc, Marke aus werk.txt und eine Prüfsumme über das ganze
# Dateisystem (Namen, Größen, Inhalte; ohne werk.txt). werkzeuge/pruefsumme.py im Repo
# pbc-python-games enthält denselben Code; damit rechnet werksabbild.py beim Bauen die
# Prüfsumme aus, die in der Marke steht. Beide müssen gleich bleiben.
GERAETECODE = """
import sys, os
try:
    import pbc
    _p = 'ja'
except Exception:
    _p = 'nein'
def _summe():
    import hashlib, binascii
    h = hashlib.sha256()
    for n in sorted(os.listdir()):
        if n == 'werk.txt':
            continue
        st = os.stat(n)
        if st[0] & 0x4000:
            h.update(('%s/' % n).encode())
            continue
        h.update(('%s:%d:' % (n, st[6])).encode())
        with open(n, 'rb') as f:
            while True:
                b = f.read(1024)
                if not b:
                    break
                h.update(b)
    return binascii.hexlify(h.digest()).decode()[:16]
try:
    _w = open('werk.txt').read().strip()
except Exception:
    _w = ''
try:
    _s = _summe()
except Exception:
    _s = '?'
print('<<' + sys.implementation._machine + '|' + _p + '|' + _w + '|' + _s + '>>')
"""


def micropython_umschalten(port, behalten=None):
    """Schickt einen PBC+ mit MicroPython in den Bootmodus. Ergebnis: (ok, meldung).
    Ist er genau im Zustand der Firmware mit der Marke behalten (Fassung und unverändertes
    Dateisystem), läuft er weiter: ('bleibt', meldung)."""
    with serial.Serial(port, 115200, timeout=0.1, write_timeout=2) as s:
        for _ in range(6):                                  # laufendes Programm anhalten
            s.write(b'\r\x03\x03')
            if _bis(s, b'>>> ', 0.8):
                break
        else:
            return False, 'antwortet nicht'
        time.sleep(0.2)
        s.reset_input_buffer()
        s.write(b'\x01')                                    # Roh-REPL: kein Echo, kein Einrücken
        if not _bis(s, b'CTRL-B to exit\r\n>', 3):
            return False, 'antwortet nicht verständlich'
        code = GERAETECODE.encode() + b'\x04'
        for i in range(0, len(code), 256):                  # nicht schneller, als das Gerät liest
            s.write(code[i:i + 256])
            time.sleep(0.01)
        aus = _bis(s, b'>>', 20)
        s.write(b'\x02')                                    # zurück in die normale REPL
        _bis(s, b'>>> ', 2)
        if not aus or b'<<' not in aus:
            return False, 'antwortet nicht verständlich'
        teile = aus.split(b'<<')[-1].split(b'>>')[0].decode('utf-8', 'replace').split('|')
        if len(teile) != 4:
            return False, 'antwortet nicht verständlich'
        name, pbc, werk, summe = teile
        if 'PicoBoy' not in name and pbc != 'ja':
            return False, 'kein PBC+ („%s“)' % name
        if behalten and behalten.count(':') == 2 and werk == behalten and summe == behalten.split(':')[2]:
            try:
                s.write(b'\x04')                             # Neustart, damit das Startmenü wieder läuft
                s.flush()
                time.sleep(0.3)
            except (OSError, serial.SerialException):
                pass
            titel = ARTEN['schul' if 'SCHUL' in behalten else 'werk'][0]
            return 'bleibt', 'ist im Auslieferungszustand (%s %s)' % (titel, behalten.split(':')[1])
        if behalten and werk.split(':')[:2] == behalten.split(':')[:2]:
            name += ', Dateien verändert'
        try:
            s.write(b'import machine; machine.bootloader()\r\n')
            s.flush()
            time.sleep(0.3)                                 # erst ankommen lassen, dann schließen
        except (OSError, serial.SerialException):
            pass                                            # das Gerät ist schon weg
    return True, name


def arduino_umschalten(port):
    s = serial.Serial()
    s.port, s.baudrate = port, 1200
    s.open()
    try:
        s.dtr = False
    finally:
        s.close()
    return True, 'Arduino-Sketch'


# ---------------------------------------------------------------- Ablauf

class Flasher:
    """Ein Aufruf von schritt() sieht einmal nach und erledigt, was ansteht."""

    def __init__(self, uf2, log, fortschritt=lambda a: None, immer=False):
        self.uf2, self.log, self.fortschritt, self.immer = uf2, log, fortschritt, immer
        self.behalten = 0
        self.fehler = 0
        self.ereignis = lambda art, text='': None     # fürs Fenster: was gerade passiert
        self.zaehler = 0
        self.vergessen()

    def vergessen(self):
        self.bekannt = {}           # port -> Zahl der Fehlversuche oder None (erledigt)
        self.laufwerke = set()      # schon behandelte Bootlaufwerke
        self.umgeschaltet = []      # [(seriennummer, zeit)] wartet auf sein Laufwerk
        self.erwartet = []          # [(seriennummer oder None, frist)] frisch bespielt

    def schritt(self):
        jetzt = time.time()
        self.umgeschaltet = [u for u in self.umgeschaltet if jetzt - u[1] < WARTEN_AUF_LAUFWERK]
        self.erwartet = [e for e in self.erwartet if e[1] > jetzt]

        da = bootlaufwerke(self.log)
        self.laufwerke &= set(da)
        for lw in da:
            if lw in self.laufwerke:
                continue
            self.laufwerke.add(lw)
            sn = self.umgeschaltet.pop(0)[0] if self.umgeschaltet else None
            self.log('Bootmodus an %s: schreibe %s …' % (lw, self.uf2[0]))
            self.ereignis('schreibe')
            try:
                uf2_kopieren(self.uf2, lw, self.fortschritt)
            except OSError as e:
                self.log('  FEHLER beim Schreiben: %s' % e)
                self.fehler += 1
                self.ereignis('fehler', str(e))
                continue
            self.zaehler += 1
            self.erwartet.append((sn, time.time() + WARTEN_NACH_FLASH))
            self.log('  fertig, Gerät Nr. %d startet neu. Es kann abgezogen werden.' % self.zaehler)
            self.ereignis('fertig', 'Gerät Nr. %d' % self.zaehler)

        p = ports()
        for name in [n for n in self.bekannt if n not in p]:
            del self.bekannt[name]
        for name, (pid, sn) in p.items():
            if name in self.bekannt and self.bekannt[name] is None:
                continue
            if name not in self.bekannt:
                treffer = [e for e in self.erwartet if e[0] == sn and sn] or \
                          [e for e in self.erwartet if e[0] is None]
                if treffer:                                 # eben bespielt und wieder da
                    self.erwartet.remove(treffer[0])
                    self.bekannt[name] = None
                    continue
                self.bekannt[name] = 0
            try:
                if pid == PID_MICROPYTHON:
                    ok, text = micropython_umschalten(name, None if self.immer else fassung(self.uf2))
                else:
                    ok, text = arduino_umschalten(name)
            except (OSError, serial.SerialException) as e:
                ok, text = None, str(e)
            if ok == 'bleibt':
                self.bekannt[name] = None
                self.behalten += 1
                self.log('%s: %s, bleibt, wie er ist.' % (name, text))
                self.ereignis('bleibt', text)
            elif ok:
                self.bekannt[name] = None
                self.umgeschaltet.append((sn, time.time()))
                self.log('%s: %s, schalte in den Bootmodus.' % (name, text))
                self.ereignis('umschalten', text)
            elif ok is None and self.bekannt[name] < 4:     # Port noch belegt: gleich nochmal
                self.bekannt[name] += 1
            else:
                self.bekannt[name] = None
                self.log('%s: %s, bleibt unberührt.' % (name, text))
                self.ereignis('uebersprungen', '%s: %s' % (name, text))


def konsole(uf2, immer=False):
    if not uf2:
        raise SystemExit('Keine Firmware: weder von GitHub noch eingebaut noch als Datei.')
    fl = Flasher(uf2, lambda s: print(time.strftime('%H:%M:%S'), s, flush=True), immer=immer)
    print('Aktiv mit %s\nJeder PBC+ am Rechner wird jetzt überschrieben. Ende mit Strg+C.' % uf2[0])
    try:
        while True:
            fl.schritt()
            time.sleep(0.7)
    except KeyboardInterrupt:
        print('\nBeendet, %d Gerät(e) bespielt, %d waren unverändert.' % (fl.zaehler, fl.behalten))


def fenster(key='werk', online=True, immer=False, datei=None):
    import tkinter as tk

    if WINDOWS:                                             # sonst skaliert Windows das Fenster unscharf hoch
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    # Farben wie im PBC+ Studio und im Startmenü des Geräts
    BG0, BG1, BG2, RAND = '#0e1116', '#161b22', '#1f2630', '#2d3642'
    FG0, FG2 = '#e6edf3', '#8b96a3'
    BLAU, GRUEN, ROT, GELB = '#4f9eff', '#3fb950', '#f85149', '#ffab19'

    w = tk.Tk()
    w.title('PBC+ Autoflash')
    w.configure(bg=BG0)
    # Alles in Punkt bzw. mit dem Faktor f bemessen, damit es bei jeder Bildschirmskalierung
    # (100 %, 150 %, 200 %) gleich aussieht.
    f = w.winfo_fpixels('1i') / 96.0
    px = lambda n: max(1, int(round(n * f)))
    S = lambda groesse, *stil: ('TkDefaultFont', groesse) + stil

    try:                                                    # Fenstersymbol: ein kleiner PBC+
        bild = tk.PhotoImage(width=32, height=32)
        bild.put(BLAU, to=(7, 1, 25, 31))
        bild.put(BG0, to=(9, 3, 23, 19))
        bild.put(FG0, to=(11, 23, 14, 26))
        bild.put(GELB, to=(18, 22, 20, 24))
        bild.put(ROT, to=(21, 25, 23, 27))
        w.iconphoto(True, bild)
    except tk.TclError:
        pass

    meldungen = queue.Queue()
    aktiv = threading.Event()
    ende = threading.Event()
    fw = {key: datei} if datei else {}                      # in dieser Sitzung schon geholt
    laedt = set()
    log = lambda s: meldungen.put(('log', s))
    fl = Flasher(None, log, lambda a: meldungen.put(('anteil', a)), immer)
    fl.ereignis = lambda art, t='': meldungen.put(('ereignis', (art, t)))
    nr = tk.IntVar(value=[k[0] for k in KATALOG].index(key))
    zurueck = [0.0]                                         # wann die Anzeige wieder „Warte auf Gerät“ zeigt

    # ---- Kopf
    kopf = tk.Frame(w, bg=BG2)
    kopf.pack(fill='x')
    tk.Label(kopf, text='PBC+', bg=BG2, fg=BLAU, font=S(15, 'bold')).pack(side='left', padx=(px(16), px(6)), pady=px(10))
    tk.Label(kopf, text='Autoflash', bg=BG2, fg=FG0, font=S(15)).pack(side='left')
    innen = tk.Frame(w, bg=BG0)
    innen.pack(fill='both', expand=True, padx=px(16), pady=px(14))

    # ---- Firmware-Karte (ein Klick klappt die Liste auf)
    karte = tk.Frame(innen, bg=BG2, highlightthickness=px(1), highlightbackground=RAND, cursor='hand2')
    karte.pack(fill='x')
    pfeil = tk.Label(karte, text='▼', bg=BG2, fg=FG2, font=S(14), padx=px(14))
    pfeil.pack(side='right', fill='y')
    k_innen = tk.Frame(karte, bg=BG2)
    k_innen.pack(side='left', fill='x', expand=True, padx=px(14), pady=px(10))
    k_ueber = tk.Label(k_innen, text='FIRMWARE', bg=BG2, fg=FG2, font=S(8, 'bold'), anchor='w')
    k_ueber.pack(fill='x')
    titel = tk.Label(k_innen, bg=BG2, fg=FG0, font=S(17, 'bold'), anchor='w')
    titel.pack(fill='x')
    hinweis = tk.Label(k_innen, bg=BG2, fg=FG2, font=S(10), anchor='w', justify='left', wraplength=px(560))
    hinweis.pack(fill='x', pady=(px(2), 0))
    hinweis.bind('<Configure>', lambda e: hinweis.config(wraplength=max(px(200), e.width - px(4))))
    meta = tk.Label(k_innen, bg=BG2, fg=BLAU, font=S(9), anchor='w')
    meta.pack(fill='x', pady=(px(4), 0))
    liste = tk.Menu(w, tearoff=False, font=S(12), bg=BG2, fg=FG0, activebackground=BLAU,
                    activeforeground=BG0, bd=0, relief='flat')
    for i, k in enumerate(KATALOG):
        if k[0] in ('micropython', 'nuke'):
            liste.add_separator()
        liste.add_command(label='  %s  ' % k[1], command=lambda i=i: (nr.set(i), wechsel()),
                          foreground=ROT if k[0] == 'nuke' else FG0)
    for teil in (karte, pfeil, k_innen, k_ueber, titel, hinweis, meta):
        teil.bind('<Button-1>', lambda e: liste.tk_popup(karte.winfo_rootx(),
                                                          karte.winfo_rooty() + karte.winfo_height()))

    # ---- Schalter
    knopf = tk.Button(innen, text='Aktivieren', fg='white', bg='#238636', activebackground='#2ea043',
                      activeforeground='white', disabledforeground='#c9d1d9', relief='flat', bd=0,
                      highlightthickness=0, font=S(16, 'bold'), cursor='hand2')
    knopf.pack(fill='x', pady=(px(12), 0), ipady=px(10))

    # ---- Zustand: darauf schaut man beim Bespielen
    feld = tk.Frame(innen, bg=BG1, highlightthickness=px(1), highlightbackground=RAND)
    feld.pack(fill='x', pady=(px(12), 0))
    streifen = tk.Frame(feld, bg=FG2, width=px(4))
    streifen.pack(side='left', fill='y')
    f_innen = tk.Frame(feld, bg=BG1)
    f_innen.pack(side='left', fill='x', expand=True, padx=px(12), pady=px(7))
    f_zeile = tk.Frame(f_innen, bg=BG1)
    f_zeile.pack(fill='x')
    gross = tk.Label(f_zeile, bg=BG1, fg=FG2, font=S(13, 'bold'), anchor='w')
    gross.pack(side='left')
    klein = tk.Label(f_zeile, bg=BG1, fg=FG2, font=S(10), anchor='w')
    klein.pack(side='left', fill='x', expand=True, padx=(px(10), 0))
    balken = tk.Canvas(f_innen, height=px(4), bg=BG2, highlightthickness=0)
    balken.pack(fill='x', pady=(px(5), 0))
    fuellung = balken.create_rectangle(0, 0, 0, px(4), fill=BLAU, width=0)

    def zustand(text, unter='', farbe=FG2, anteil=None):
        gross.config(text=text, fg=farbe)
        klein.config(text=unter)
        streifen.config(bg=farbe)
        balken.itemconfig(fuellung, fill=farbe)
        balken.coords(fuellung, 0, 0, balken.winfo_width() * (anteil or 0), px(4))

    # ---- Protokoll zum Nachlesen
    tk.Label(innen, text='PROTOKOLL', bg=BG0, fg=FG2, font=S(8, 'bold'), anchor='w').pack(fill='x', pady=(px(14), px(2)))
    rahmen = tk.Frame(innen, bg=BG1, highlightthickness=px(1), highlightbackground=RAND)
    rahmen.pack(fill='both', expand=True)
    leiste = tk.Scrollbar(rahmen, width=px(14), bg=BG2, troughcolor=BG1, activebackground=RAND,
                          relief='flat', bd=0, highlightthickness=0)
    leiste.pack(side='right', fill='y')
    text = tk.Text(rahmen, width=72, height=8, state='disabled', bg=BG1, fg=FG2, font=('TkFixedFont', 9),
                   relief='flat', bd=0, highlightthickness=0, padx=px(8), pady=px(6), wrap='word',
                   yscrollcommand=leiste.set)
    text.pack(side='left', fill='both', expand=True)
    leiste.config(command=text.yview)
    text.tag_config('gut', foreground=GRUEN)
    text.tag_config('schlecht', foreground=ROT)

    def gewaehlt():
        return KATALOG[nr.get()][0]

    def warte():
        zustand('Warte auf Gerät', 'bisher %d bespielt' % fl.zaehler if fl.zaehler else '', BLAU)

    def aus(unter=''):
        aktiv.clear()
        knopf.config(text='Aktivieren', bg='#238636', activebackground='#2ea043', state='normal')
        zustand('Aus', unter)

    def an():
        fl.uf2 = fw[gewaehlt()]
        aktiv.set()
        knopf.config(text='Anhalten', bg='#b62324', activebackground='#da3633', state='normal')
        warte()

    def wechsel():
        """Eine andere Firmware gilt erst nach erneutem Aktivieren."""
        k = KATALOG[nr.get()]
        nuke = k[0] == 'nuke'
        titel.config(text=k[1], fg=ROT if nuke else FG0)
        hinweis.config(text=k[2], fg='#ffb3ad' if nuke else FG2)
        karte.config(highlightbackground=ROT if nuke else RAND)
        uf2 = fw.get(k[0])
        m = (fassung(uf2) or '').split(':') if uf2 else []
        meta.config(text='%s%s  ·  %.1f MB' % ('Fassung %s  ·  ' % m[1] if len(m) > 1 else '', uf2[0], len(uf2[1]) / 1e6)
                    if uf2 else 'wird beim Aktivieren von GitHub geholt')
        if aktiv.is_set():
            aus('andere Firmware gewählt')

    def holen(k):
        uf2 = firmware_holen(k, online, log, lambda a: meldungen.put(('laden', (k, a))))
        meldungen.put(('geholt', (k, uf2)))

    def schalten():
        k = gewaehlt()
        if aktiv.is_set():
            aus()
        elif k in fw:
            an()
        elif k not in laedt:                                # erst jetzt wird die Datei gebraucht
            laedt.add(k)
            knopf.config(text='Hole Firmware …', state='disabled')
            zustand('Hole Firmware', TITEL[k], GELB, 0)
            threading.Thread(target=holen, args=(k,), daemon=True).start()

    knopf.config(command=schalten)

    def arbeiten():
        war_aktiv = False
        while not ende.is_set():
            if aktiv.is_set():
                try:
                    fl.schritt()
                except Exception as e:                      # das Fenster soll nicht stehen bleiben
                    log('FEHLER: %r' % e)
                war_aktiv = True
            elif war_aktiv:
                fl.vergessen()
                war_aktiv = False
            time.sleep(0.7)

    def anzeigen():
        try:
            while True:
                art, wert = meldungen.get_nowait()
                if art == 'log':
                    marke = 'schlecht' if 'FEHLER' in wert else 'gut' if 'fertig' in wert else ''
                    text.config(state='normal')
                    text.insert('end', time.strftime('%H:%M:%S ') + wert + '\n', marke)
                    text.see('end')
                    text.config(state='disabled')
                elif art == 'laden':
                    if wert[0] == gewaehlt() and not aktiv.is_set():
                        zustand('Hole Firmware', '%s  ·  %d %%' % (TITEL[wert[0]], wert[1] * 100), GELB, wert[1])
                elif art == 'geholt':
                    k, uf2 = wert
                    laedt.discard(k)
                    if uf2:
                        fw[k] = uf2
                        log('%s: %s' % (TITEL[k], uf2[0]))
                    else:
                        log('FEHLER: %s ist nicht zu bekommen (kein Netz und nichts gespeichert).' % TITEL[k])
                    if k == gewaehlt() and not aktiv.is_set():
                        wechsel()
                        an() if uf2 else aus('Firmware nicht zu bekommen')
                elif not aktiv.is_set():
                    pass                                    # Nachzügler nach dem Anhalten
                elif art == 'anteil':
                    if wert < 1:
                        zustand('Schreibe …', '%d %%' % (wert * 100), GELB, wert)
                elif art == 'ereignis':
                    was, t = wert
                    zurueck[0] = time.time() + 8
                    if was == 'schreibe':
                        zustand('Schreibe …', '', GELB, 0)
                        zurueck[0] = 0
                    elif was == 'fertig':
                        zustand('Fertig', '%s kann abgezogen werden' % t, GRUEN, 1)
                    elif was == 'bleibt':
                        zustand('Unverändert', t, GRUEN, 1)
                    elif was == 'umschalten':
                        zustand('Schalte um …', '', GELB, 0)
                        zurueck[0] = time.time() + 25
                    elif was == 'fehler':
                        zustand('Fehler', t, ROT)
                    else:
                        zustand('Übersprungen', t, FG0)
        except queue.Empty:
            pass
        if aktiv.is_set() and zurueck[0] and time.time() > zurueck[0]:
            zurueck[0] = 0
            warte()
        w.after(150, anzeigen)

    if serial is None:
        log('pyserial fehlt (pip install pyserial): nur Geräte im Bootmodus werden bespielt.')
    wechsel()
    aus()
    w.update_idletasks()
    w.minsize(px(520), w.winfo_reqheight())
    threading.Thread(target=arbeiten, daemon=True).start()
    anzeigen()
    w.protocol('WM_DELETE_WINDOW', lambda: (ende.set(), w.destroy()))
    w.mainloop()


def main():
    arg = sys.argv[1:]
    if '-h' in arg or '--help' in arg:
        raise SystemExit(__doc__)
    if '--liste' in arg:
        for k in KATALOG:
            print('%-13s %s\n              %s' % (k[0], k[1], k[2]))
        return
    key = 'schul' if '--schul' in arg else 'werk'
    for a in arg:
        if a.startswith('--firmware='):
            key = a.split('=', 1)[1]
            if key not in TITEL:
                raise SystemExit('Unbekannte Firmware „%s“, siehe --liste.' % key)
    dateien = [a for a in arg if not a.startswith('--')]
    if '--einbetten' in arg:
        ziel = [a for a in dateien if a.endswith('.py')]
        return einbetten(['werk', 'schul', 'nuke'], ziel[0] if ziel else os.path.join(HERE, 'dist', 'autoflash.py'))
    online = '--offline' not in arg
    datei = None
    if dateien:
        try:
            datei = uf2_laden(dateien[0])
        except (OSError, ValueError) as e:
            raise SystemExit(str(e))
        if key == 'werk' and '--firmware=werk' not in arg:
            key = art_von(datei)
    if '--konsole' in arg:
        if serial is None:
            print('pyserial fehlt (pip install pyserial): nur Geräte im Bootmodus werden bespielt.')
        konsole(datei or firmware_holen(key, online, print), '--immer' in arg)
    else:
        fenster(key, online, '--immer' in arg, datei)

if __name__ == '__main__':
    main()
