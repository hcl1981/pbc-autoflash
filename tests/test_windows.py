"""Prüft unter echtem Windows, was ohne PBC+ geht. Es wird nichts aktiviert."""
import os, sys, tempfile, tkinter as tk, winreg

sys.stdout.reconfigure(line_buffering=True)                 # os._exit am Ende leert keinen Puffer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import autoflash as A


def wert():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, A.Fensterruhe.REG) as k:
            return winreg.QueryValueEx(k, 'DisableAutoplay')[0]
    except OSError:
        return None


assert A.WINDOWS and A.serial, 'pyserial fehlt'
print('Bootlaufwerke:', A.bootlaufwerke(), ' Ports:', A.ports())

with tempfile.TemporaryDirectory() as o:
    daten, stand = os.urandom(300000), []
    A.uf2_kopieren(('x.uf2', daten), o, stand.append)
    assert open(os.path.join(o, 'werk.uf2'), 'rb').read() == daten and len(stand) == 5 and stand[-1] == 1
    open(os.path.join(o, 'INFO_UF2.TXT'), 'w').write('Board-ID: RP2350\n')
    assert A._ist_bootlaufwerk(o)
print('ok     Schreiben mit Fortschritt')

vorher = wert()
r = A.Fensterruhe(print)
r.an()
assert wert() == 1
r.aus()
assert wert() == vorher and not os.path.exists(r.datei), (vorher, wert())
print('ok     Automatische Wiedergabe ab- und zurückgestellt, vorher:', vorher)

echt = tk.Tk.mainloop


def kurz(w):
    w.after(3000, w.destroy)
    echt(w)


tk.Tk.mainloop = kurz
tk.Tk.report_callback_exception = lambda *a: (sys.__excepthook__(*a[1:]), os._exit(1))
A.fenster(online=False)
print('ok     Fenster öffnet sich')
print('ALLES OK')
os._exit(0)
