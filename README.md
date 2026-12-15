# PBC+ Autoflash

Setzt jeden **PicoBoy Color Plus**, der am Rechner hängt oder angesteckt wird, automatisch auf
eine gewählte Firmware. Gedacht für alle, die viele Geräte nacheinander bespielen oder
zurücksetzen: Klassensätze, Auslieferung, Verleih. Für Windows und Linux.

![Das Fenster von PBC+ Autoflash](bilder/fenster.png)

## Starten

Gebraucht werden Python 3 und das Paket `pyserial`:

```
pip install pyserial
python3 autoflash.py
```

Unter Linux gehört Tk dazu (`sudo apt install python3-tk`), unter Windows ist es bei Python
dabei. Firmware wählen, **Aktivieren** drücken, Geräte anstecken. Solange der Schalter an ist,
wird **jedes** angesteckte Gerät überschrieben.

## Was mit welchem Gerät passiert

| Zustand des PBC+ | Was passiert |
|---|---|
| neu und leer, oder mit gehaltenem BOOTSEL eingesteckt | wird sofort bespielt und startet neu |
| MicroPython läuft | Programm wird angehalten, das Gerät in den Bootmodus geschickt und bespielt |
| ein Arduino-Sketch läuft | wird über das 1200-Baud-Signal in den Bootmodus geschickt und bespielt |
| eine C-Firmware läuft (PBCemu, SPARKADE, Spiele) | dort ist USB aus: BOOTSEL beim Einstecken halten |

Ein Gerät wird je Einstecken einmal bespielt. Wer es abzieht und wieder ansteckt, bekommt es
erneut bespielt.

## Zurücksetzen

Werks- und Schul-Firmware ersetzen das ganze Dateisystem des Geräts: eigene Programme, Bilder
und Bestwerte sind danach weg. Ein Gerät, das die gewählte Firmware schon in derselben Fassung
hat **und** dessen Dateien unverändert sind, bleibt, wie es ist (das Werkzeug lässt das Gerät
eine Prüfsumme über alle Dateien rechnen). Sobald eine Datei dazugekommen, geändert oder
gelöscht ist, wird neu bespielt. `--immer` bespielt jedes Gerät.

## Die Firmwares

| Eintrag | Inhalt |
|---|---|
| Werks-Firmware | MicroPython, Startmenü und alle Spiele, so wie der PBC+ ausgeliefert wird |
| Schul-Firmware | MicroPython und das Startmenü, ohne Spiele |
| MicroPython pur | nur MicroPython; ein vorhandenes Dateisystem bleibt stehen |
| PBC-08 | PICO-8-Player |
| PBCemu | alle Emulatoren mit Gerätewahl und Spieleliste |
| SPARKADE | 16 Arcade-Spiele |
| Jump 'n Bump, i2collection | Spiele für zwei gekoppelte Geräte |
| Rushtown, Micropolis, Tyrian, Super Transball 2, Noiz2sa, Spout | einzelne Spiele |
| Flash-Nuke | löscht den **ganzen** Speicher des Geräts |

Eine Firmware wird erst geholt, wenn sie gebraucht wird, und zwar die neueste Fassung von
GitHub: Werks- und Schul-Firmware aus den
[Releases von pbc-python-games](https://github.com/hcl1981/pbc-python-games/releases), die
anderen aus [pbc-plus](https://github.com/hcl1981/pbc-plus),
[pbc-sparkade](https://github.com/hcl1981/pbc-sparkade) und
[pbc-08](https://github.com/hcl1981/pbc-08). Geladenes bleibt im Benutzerordner; ohne Netz wird
die zuletzt geladene Fassung genommen.

**Flash-Nuke** ist kein Spiel. Eine UF2 überschreibt nur den Bereich, den die neue Firmware
braucht; weiter oben im Speicher bleiben Reste stehen (ein altes Dateisystem, ROMs,
Spielstände). Flash-Nuke räumt alles weg. Danach ist der PBC+ leer und meldet sich beim
nächsten Einstecken von selbst im Bootmodus.

## Ohne Fenster, ohne Netz

```
python3 autoflash.py --konsole                 Werks-Firmware, aktiv bis Strg+C
python3 autoflash.py --konsole --schul         Schul-Firmware
python3 autoflash.py --konsole --firmware=sparkade
python3 autoflash.py --liste                   alle Firmwares mit Erklärung
python3 autoflash.py --offline                 nichts von GitHub holen
python3 autoflash.py --einbetten               schreibt dist/autoflash.py: eine einzelne Datei,
                                               die Werks-Firmware, Schul-Firmware und Flash-Nuke
                                               in sich trägt (für Rechner ohne Netz)
```

## Vorsicht

- Im Bootmodus lässt sich ein PBC+ nicht von einem anderen RP2350-Board (etwa einem Pico 2)
  unterscheiden; so eines würde ebenfalls überschrieben.
- Das 1200-Baud-Signal geht an jedes Board mit der USB-Kennung von Raspberry Pi, auf dem ein
  Arduino-Sketch läuft. Solche Boards sollten nicht am Rechner hängen, solange der Schalter an ist.
- Boards mit MicroPython, die kein PBC+ sind, bleiben unberührt: Das Werkzeug fragt vorher den
  Namen des Boards ab.

## Stand

Der Ablauf ist mit nachgestellten Geräten und im Emulator
[PBConPC](https://github.com/hcl1981/PBConPC) geprüft, der Abruf von GitHub gegen die echten
Repos. Unter Windows ist es noch nicht gelaufen.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Die Firmwares haben ihre eigenen Lizenzen, sie stehen in den
jeweiligen Repos.
