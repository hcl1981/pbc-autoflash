Setzt jeden PicoBoy Color Plus, der angesteckt wird, auf eine gewählte Firmware, auch mehrere gleichzeitig.

- **Windows:** `autoflash.exe` laden und starten. Sie ist nicht signiert, deshalb warnt Windows beim ersten Start: „Weitere Informationen“, dann „Trotzdem ausführen“.
- **Linux:** `autoflash.py`, dazu `sudo apt install python3-tk python3-serial`.

**Achtung:** Solange der Schalter an ist, wird jedes angesteckte Gerät überschrieben.

Unter Linux mit echten PBC+ im Einsatz. Unter Windows startet das Programm, mit einem echten Gerät ist es dort noch nicht geprüft.

**Neu in 1.2:** Pico Playground (20 Arcade-Spiele, jedes in seiner eigenen Welt) steht in der Auswahl und ersetzt SPARKADE, das nicht mehr gepflegt wird. Auch Pico Playground meldet sich am USB und wird ohne BOOTSEL-Taste überschrieben.
