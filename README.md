# Etikettenstudio – Avery Zweckform 4781

Lokale Desktop-Anwendung zum Platzieren eines einzelnen Motivs auf einem A4-Bogen mit 12 Avery-4781-Etiketten. `main.py` öffnet ein eigenes pywebview-Fenster – keinen Browser-Tab und keine Webseite. Die HTML/CSS/JS-Oberfläche ist lokal eingebettet; es gibt keinen separaten Webserver, keinen Hintergrunddienst und keinen Autostart.

## Start

Python 3.10 oder neuer installieren, im Projektordner einmalig Abhängigkeiten installieren und anschließend starten:

```text
python -m pip install -r requirements.txt
python main.py
```

Auf diesem PC liegt zusätzlich die Desktop-Verknüpfung `Etikettenstudio - Avery 4781`; sie startet `main.py` ohne Konsolenfenster. Das zugehörige Mehrgrößen-Icon liegt als `Etikettenstudio.ico` im Projektordner.

Beim Start öffnet sich der Dateidialog direkt im Netzwerkordner `\\Walhalla\Gemuese\Werbung\Etiketten` und filtert zunächst nur GIMP-XCF-Dateien. Ist der Netzwerkordner nicht erreichbar, startet der Dialog im Projektordner. Der Dialog kann abgebrochen werden; über „Motiv auswählen“ lassen sich danach manuell auch PNG, JPEG, WEBP, BMP und TIFF öffnen. XCF-Dateien werden mit dem mitgelieferten Python-Decoder gerendert; wenn eine Datei nicht unterstützt wird, kann GIMP lokal als Fallback dienen. Auf Windows benötigt pywebview außerdem eine WebView2-Runtime.

## Bogenformat und Druck

Die Vorlage verwendet A4 (210 × 297 mm), 12 Etiketten (2 × 6) und das Produktmaß 97 × 42,3 mm. Da die beigefügte ODT-Datei keine Etiketten-Geometrie enthält, sind die Startpositionen von 8 mm links und 21,6 mm oben sowie 0 mm Zwischenraum symmetrisch aus den bekannten Produktmaßen abgeleitet. Die Druckversatzfelder verschieben alle Etiketten; nicht mehr vollständig auf den Bogen passende Werte werden abgewiesen.

Die Vorschau skaliert das Motiv exakt auf die Etikettenfläche. Bei einem abweichenden Seitenverhältnis wird das Bild entsprechend gestreckt. Der Testdruck erzeugt einen A4-Kontrollbogen mit Umrissen und Diagonalen statt des Motivs.

Unter Linux/macOS werden Drucker, Papierfächer und Simplex-/Duplexmöglichkeiten über CUPS abgefragt. A4, der gewählte Druckmodus und das ausgewählte Fach werden als CUPS-Auftragsoptionen übergeben; ein verfügbares Mehrzweck-/Bypassfach ist vorausgewählt. Unter Windows werden die verfügbaren Fächer und Duplexmodi vom Druckertreiber abgefragt. Der Druckmodus (Simplex standardmäßig) und das Papierfach werden als auftragsbezogene DEVMODE-Einstellungen direkt an den Windows-Druckertreiber übergeben; gedruckt wird nativ über GDI, ohne PDF-Anwendung oder Änderung der globalen Druckervoreinstellungen. A4 Hochformat wird vor dem Start des Druckauftrags geprüft.

## Projektdateien

- `main.py` – Python-Backend, Layout, Bildverarbeitung, Druckerabfrage und PDF-Ausgabe
- `ui/` – lokale HTML/CSS/JavaScript-Oberfläche
- `requirements.txt` – Laufzeitabhängigkeiten
- `tests/` – gezielte Layout- und PDF-Tests
