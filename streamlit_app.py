from __future__ import annotations

from io import BytesIO

import pandas as pd
import streamlit as st


st.set_page_config(
    page_title="NK-Prüfagent CH GREM",
    page_icon="🧾",
    layout="wide",
)


st.title("🧾 NK-Prüfagent CH GREM")
st.caption("Arbeitsoberfläche zur strukturierten Sichtung von Nebenkosten-Exporten")

st.info(
    "Proof of Concept: Die App unterstützt die Datenkontrolle, ersetzt aber keine "
    "manuelle fachliche oder rechtliche Prüfung. Ergebnisse sind Hinweise und "
    "dürfen nicht ungeprüft als Fehler oder Freigabeentscheid verwendet werden."
)

st.markdown(
    "Lade anonymisierte oder synthetische Excel-Dateien hoch. Die Dateien werden "
    "in dieser App-Sitzung verarbeitet und nicht durch die Anwendung in ein "
    "Repository geschrieben. Verwende keine vertraulichen oder personenbezogenen Daten."
)

uploads = st.file_uploader(
    "Excel-Dateien auswählen (.xlsx, .xlsm)",
    type=["xlsx", "xlsm"],
    accept_multiple_files=True,
)

if not uploads:
    st.markdown(
        "### Unterstützte erste Prüfschritte\n"
        "- Tabellenblätter und Spaltenstruktur sichten\n"
        "- Kopfzeile pro Tabellenblatt festlegen\n"
        "- Leere Zeilen, exakte Duplikate und fehlende Werte in ausgewählten Spalten erkennen\n"
        "- Sichtbare Daten und Hinweise als CSV exportieren"
    )
    st.stop()

workbooks: list[tuple[str, bytes, list[str]]] = []
for upload in uploads:
    content = upload.getvalue()
    try:
        excel_file = pd.ExcelFile(BytesIO(content), engine="openpyxl")
        workbooks.append((upload.name, content, excel_file.sheet_names))
    except Exception as exc:  # Excel parser errors vary by file and engine.
        st.error(f"{upload.name}: Datei konnte nicht gelesen werden ({exc}).")

if not workbooks:
    st.warning("Keine lesbare Excel-Datei vorhanden.")
    st.stop()

workbook_labels = [name for name, _, _ in workbooks]
selected_workbook_name = st.selectbox("Arbeitsmappe", workbook_labels)
selected_workbook = next(item for item in workbooks if item[0] == selected_workbook_name)
_, workbook_bytes, sheet_names = selected_workbook

if not sheet_names:
    st.warning("Die Arbeitsmappe enthält keine Tabellenblätter.")
    st.stop()

selected_sheet = st.selectbox("Tabellenblatt", sheet_names)
try:
    raw = pd.read_excel(
        BytesIO(workbook_bytes),
        sheet_name=selected_sheet,
        header=None,
        engine="openpyxl",
    )
except Exception as exc:
    st.error(f"Tabellenblatt konnte nicht gelesen werden ({exc}).")
    st.stop()

if raw.empty:
    st.warning("Das ausgewählte Tabellenblatt ist leer.")
    st.stop()

st.subheader("Tabellenstruktur")
stat_cols = st.columns(3)
stat_cols[0].metric("Zeilen (inkl. Kopf-/Leerzeilen)", f"{len(raw):,}".replace(",", "'"))
stat_cols[1].metric("Spalten", len(raw.columns))
stat_cols[2].metric("Tabellenblätter", len(sheet_names))

with st.expander("Rohdaten ansehen (erste 30 Zeilen)", expanded=False):
    st.dataframe(raw.head(30), use_container_width=True, hide_index=True)

header_row = st.number_input(
    "Zeile mit Spaltenüberschriften (Excel-Zeilennummer)",
    min_value=1,
    max_value=len(raw),
    value=1,
    help="Wähle die Zeile, in der die Spaltennamen stehen. Die Zeilennummer ist 1-basiert.",
)
header_index = int(header_row) - 1
headers = []
for index, value in enumerate(raw.iloc[header_index].tolist()):
    label = str(value).strip() if pd.notna(value) else ""
    headers.append(label or f"Spalte {index + 1}")

# Keep repeated headings distinct so each column can be selected unambiguously.
seen: dict[str, int] = {}
unique_headers = []
for header in headers:
    seen[header] = seen.get(header, 0) + 1
    unique_headers.append(header if seen[header] == 1 else f"{header} ({seen[header]})")

data = raw.iloc[header_index + 1 :].copy()
data.columns = unique_headers
data.insert(0, "Excel-Zeile", data.index + 1)

blank_data_rows = data.drop(columns=["Excel-Zeile"]).isna().all(axis=1)
blank_row_count = int(blank_data_rows.sum())
data = data.loc[~blank_data_rows].reset_index(drop=True)

st.subheader("Datenprüfung")
left, right = st.columns(2)
left.metric("Datenzeilen (ohne vollständig leere Zeilen)", f"{len(data):,}".replace(",", "'"))
right.metric("Vollständig leere Zeilen nach der Kopfzeile", blank_row_count)

if data.empty:
    st.warning("Unterhalb der gewählten Kopfzeile wurden keine Datenzeilen gefunden.")
    st.stop()

value_columns = [column for column in unique_headers]
selected_required_columns = st.multiselect(
    "Spalten, in denen fehlende Werte hervorgehoben werden sollen",
    options=value_columns,
    help="Die Auswahl ist eine Datenqualitätsanzeige, keine fachliche Fehlerfeststellung.",
)

findings: list[dict[str, object]] = []

# Exact row duplicates are only a review signal; repeated amounts can be legitimate.
duplicate_mask = data[value_columns].duplicated(keep=False)
for _, row in data.loc[duplicate_mask].iterrows():
    findings.append(
        {
            "Excel-Zeile": int(row["Excel-Zeile"]),
            "Hinweis": "Exakte doppelte Datenzeile – fachlich prüfen; kann zulässig sein.",
            "Spalte": "",
        }
    )

for column in selected_required_columns:
    missing_mask = data[column].isna() | data[column].astype(str).str.strip().eq("")
    for excel_row in data.loc[missing_mask, "Excel-Zeile"].tolist():
        findings.append(
            {
                "Excel-Zeile": int(excel_row),
                "Hinweis": "Wert in ausgewählter Spalte fehlt – Vollständigkeit prüfen.",
                "Spalte": column,
            }
        )

st.subheader("Datenvorschau")
st.dataframe(data, use_container_width=True, hide_index=True)

st.subheader("Prüfhinweise")
if findings:
    findings_df = pd.DataFrame(findings).sort_values(["Excel-Zeile", "Hinweis"])
    st.warning(
        f"{len(findings_df)} Hinweis(e) gefunden. Dies sind keine automatisch bestätigten Fehler."
    )
    st.dataframe(findings_df, use_container_width=True, hide_index=True)
    st.download_button(
        "Prüfhinweise als CSV herunterladen",
        data=findings_df.to_csv(index=False).encode("utf-8-sig"),
        file_name="pruefhinweise.csv",
        mime="text/csv",
    )
else:
    st.success("Mit den ausgewählten Strukturprüfungen wurden keine Hinweise gefunden.")

st.download_button(
    "Sichtbare Daten als CSV herunterladen",
    data=data.to_csv(index=False).encode("utf-8-sig"),
    file_name="tabellendaten.csv",
    mime="text/csv",
)

st.caption(
    "Hinweis: Die App interpretiert keine Konten, Verteilschlüssel oder mietrechtlichen "
    "Sachverhalte. Prüfe jede Auffälligkeit anhand der Originalunterlagen und der "
    "vollständigen Abrechnungsperiode."
)
