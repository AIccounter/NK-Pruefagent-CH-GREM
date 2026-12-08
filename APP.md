# Streamlit-App

## Lokal starten

Voraussetzung ist Python 3.10 oder neuer.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Die App liest `.xlsx`- und `.xlsm`-Dateien, zeigt Tabellenblätter und Daten an und bietet erste strukturelle Datenqualitätsprüfungen. Wähle im UI die Kopfzeile sowie optional Spalten aus, in denen fehlende Werte markiert werden sollen. Exakte doppelte Zeilen werden als Prüfhinweis angezeigt; Wiederholungen können fachlich zulässig sein.

Die Verarbeitung ist ein Proof of Concept. Es gibt keine automatische Beurteilung von Umlagefähigkeit, Verteilschlüsseln, Beträgen oder rechtlichen Fragen. Ergebnisse müssen anhand der Originalunterlagen manuell validiert werden. Für öffentliche Tests ausschliesslich synthetische oder vollständig anonymisierte Daten verwenden.
