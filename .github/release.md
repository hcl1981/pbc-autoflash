Setzt jeden PicoBoy Color Plus, der angesteckt wird, auf eine gewählte Firmware, auch mehrere gleichzeitig.

- **Windows:** `autoflash.exe` laden und starten. Sie ist nicht signiert, deshalb warnt Windows beim ersten Start: „Weitere Informationen“, dann „Trotzdem ausführen“.
- **Linux:** `autoflash.py`, dazu `sudo apt install python3-tk python3-serial`.

**Achtung:** Solange der Schalter an ist, wird jedes angesteckte Gerät überschrieben.

Unter Linux mit echten PBC+ im Einsatz. Unter Windows startet das Programm, mit einem echten Gerät ist es dort noch nicht geprüft.

**Neu in 1.3:** Pico Playground bringt jetzt neben den 20 Arcade-Spielen 14 Duelle für zwei Geräte mit, die mit einem USB-C-Kabel verbunden werden. Ohne BOOTSEL-Taste lässt es sich überschreiben, solange sein Startbild steht; danach gehören die USB-Leitungen der Partnersuche, dann BOOTSEL halten und neu anstecken.
