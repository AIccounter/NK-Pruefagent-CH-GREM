from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import streamlit as st


st.set_page_config(page_title="NK-Prüfagent CH GREM", page_icon="🧾", layout="wide")
st.title("🧾 NK-Prüfagent CH GREM")
st.caption("Fachlich validierte Demo-Prüfung für synthetische Garaio-/Excel-Exporte")

st.warning(
    "Proof of Concept. Die App erzeugt prüfbare Hinweise, keine rechtlich verbindliche "
    "Freigabe. Originalunterlagen und vollständige Abrechnungsperioden manuell prüfen.",
    icon="⚠️",
)

ROOT = Path(__file__).resolve().parent
DEMO_FILES = {
    "Aktuelle Abrechnung": ROOT / "01_Abrechnung_Demo_2025_26.xlsx",
    "Vorjahresabrechnung": ROOT / "02_Vorjahresabrechnung_Demo_2024_25.xlsx",
    "KODI-/Verteildaten": ROOT / "03_KODI_Demodaten_2025_26.xlsx",
}


def best_sheet(path: Path) -> str:
    try:
        fallback = None
        with pd.ExcelFile(path, engine="openpyxl") as workbook:
            for sheet in workbook.sheet_names:
                frame = pd.read_excel(workbook, sheet_name=sheet, header=None)
                if len(frame) < 2:
                    continue
                if fallback is None:
                    fallback = sheet
                header = find_header_row(frame)
                names = [str(value).lower() for value in frame.iloc[header].tolist() if pd.notna(value)]
                has_account = any("konto" in name or "account" in name for name in names)
                has_amount = any(any(term in name for term in ("betrag", "chf", "netto")) for name in names)
                if has_account and has_amount:
                    return sheet
    except Exception:
        pass
    if fallback is not None:
        return fallback
    raise RuntimeError(f"Keine lesbare Tabelle in {path.name} gefunden.")


def find_header_row(frame: pd.DataFrame) -> int:
    keywords = ("konto", "kosten", "betrag", "bezeichnung", "zeile", "menge")
    for index, row in frame.iterrows():
        text = " ".join(str(value).lower() for value in row.tolist() if pd.notna(value))
        hits = sum(keyword in text for keyword in keywords)
        if hits >= 2:
            return index
    return 0


def clean_name(value: object, fallback: str) -> str:
    if pd.isna(value):
        return fallback
    text = re.sub(r"\s+", " ", str(value).strip())
    return text or fallback


def read_workbook(path: Path) -> pd.DataFrame:
    sheet = best_sheet(path)
    raw = pd.read_excel(path, sheet_name=sheet, header=None, engine="openpyxl")
    header = find_header_row(raw)
    names = [clean_name(value, f"Spalte {i + 1}") for i, value in enumerate(raw.iloc[header].tolist())]
    counts: dict[str, int] = {}
    unique_names = []
    for name in names:
        counts[name] = counts.get(name, 0) + 1
        unique_names.append(name if counts[name] == 1 else f"{name} ({counts[name]})")
    frame = raw.iloc[header + 1:].copy()
    frame.columns = unique_names
    frame.insert(0, "Excel-Zeile", frame.index + 1)
    frame = frame.loc[~frame.drop(columns=["Excel-Zeile"]).isna().all(axis=1)].copy()
    frame["__Quelle"] = path.name
    frame["__Blatt"] = sheet
    return frame


def normalize_column(frame: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    for column in frame.columns:
        if column == "Excel-Zeile" or column.startswith("__"):
            continue
        if frame[column].isna().all():
            continue
        name = str(column).lower()
        if any(candidate in name for candidate in candidates):
            return str(column)
    return None


def numeric_series(series: pd.Series) -> pd.Series:
    cleaned = series.astype("string").str.replace(r"[^0-9,.-]", "", regex=True)
    cleaned = cleaned.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(cleaned, errors="coerce")


def analyze(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    account_col = normalize_column(frame, ("konto", "account"))
    amount_col = normalize_column(frame, ("betrag", "chf", "betrag brutto", "netto"))
    quantity_col = normalize_column(frame, ("menge", "verbrauch", "quantity"))
    remarks: list[str] = []

    if account_col is None:
        remarks.append("Keine Konto-Spalte eindeutig erkannt; Kontenauswertung unvollständig.")
    if amount_col is None:
        remarks.append("Keine CHF-Betragsspalte eindeutig erkannt; Werteprüfung unvollständig.")

    data = frame.copy()
    if account_col:
        data["__Konto"] = data[account_col].astype("string").str.extract(r"([0-9]{2,6})", expand=False)
    else:
        data["__Konto"] = pd.NA
    data["__Betrag"] = numeric_series(data[amount_col]) if amount_col else pd.NA
    data["__Menge"] = numeric_series(data[quantity_col]) if quantity_col else pd.NA

    summary = (
        data.dropna(subset=["__Konto"])
        .groupby("__Konto", dropna=True)
        .agg(
            Zeilen=("Excel-Zeile", "count"),
            Betrag_CHF=("__Betrag", "sum"),
            Menge=("__Menge", "sum"),
        )
        .reset_index()
        .rename(columns={"__Konto": "Konto"})
    )

    findings = []
    if account_col is None and amount_col is None:
        score = 100
        findings.append({
            "Kategorie": "Nicht anwendbar",
            "Ampel": "⚪",
            "Hinweis": "Keine Konto- und CHF-Betragsspalte erkannt; Kontenprüfung für diese Datei übersprungen.",
        })
    elif account_col is None or amount_col is None:
        score = 45
        findings.append({"Kategorie": "Strukturfehler", "Ampel": "🔴", "Hinweis": "Konto oder Betrag konnte nicht eindeutig zugeordnet werden."})
    else:
        score = 100

    if account_col is not None or amount_col is not None:
        for column in ("__Betrag", "__Menge"):
            missing = int(data[column].isna().sum()) if column in data else 0
            if missing:
                score -= min(15, missing)
                findings.append({"Kategorie": "Vollständigkeit", "Ampel": "🟡", "Hinweis": f"{missing} fehlende oder nicht numerische Werte in {column[2:]}."})

        exact_duplicates = int(data.duplicated(subset=[c for c in data.columns if c not in ("Excel-Zeile", "__Quelle", "__Blatt")], keep=False).sum())
        if exact_duplicates:
            score -= min(10, exact_duplicates)
            findings.append({"Kategorie": "Buchungslogik", "Ampel": "🟡", "Hinweis": f"{exact_duplicates} Zeile(n) in exakten Duplikaten – fachlich prüfen."})

    if summary.empty and account_col is not None:
        score -= 30
        findings.append({"Kategorie": "Strukturfehler", "Ampel": "🔴", "Hinweis": "Keine Konten erkannt."})

    score = max(0, score)
    findings_df = pd.DataFrame(findings)
    if findings_df.empty:
        findings_df = pd.DataFrame([{"Kategorie": "Plausibilität", "Ampel": "🟢", "Hinweis": "Keine automatisierten Struktur- oder Vollständigkeitsauffälligkeiten."}])

    findings_df.attrs["score"] = score
    findings_df.attrs["remarks"] = remarks
    return summary, findings_df, remarks


mode = st.radio("Datenquelle", ["Demo-Paket laden", "Eigene Dateien hochladen"], horizontal=True)
frames = []

if mode == "Demo-Paket laden":
    use_demo = st.toggle("Alle drei Demo-Dateien einlesen", value=True)
    if use_demo:
        for label, path in DEMO_FILES.items():
            if path.exists():
                try:
                    frame = read_workbook(path)
                    frame["__Rolle"] = label
                    frames.append(frame)
                    st.success(f"{label}: {path.name}")
                except Exception as exc:
                    st.error(str(exc))
            else:
                st.error(f"Demo-Datei fehlt im Repository: {path.name}")
else:
    uploads = st.file_uploader("Excel-Exporte", type=["xlsx", "xlsm"], accept_multiple_files=True)
    if uploads:
        for upload in uploads:
            temp = ROOT / "_upload.xlsx"
            temp.write_bytes(upload.getvalue())
            try:
                frame = read_workbook(temp)
                frame["__Rolle"] = upload.name
                frames.append(frame)
            except Exception as exc:
                st.error(f"{upload.name}: {exc}")

if not frames:
    st.info("Demo-Paket laden oder eigene Excel-Dateien hochladen.")
    st.stop()

all_data = pd.concat(frames, ignore_index=True)
summary_parts = []
all_findings = []
for role in all_data["__Rolle"].drop_duplicates():
    role_data = all_data.loc[all_data["__Rolle"] == role].copy()
    role_summary, role_findings, remarks = analyze(role_data)
    if not role_summary.empty:
        role_summary.insert(0, "Dateirolle", role)
        role_summary["Score"] = int(role_findings.attrs["score"])
        summary_parts.append(role_summary)
    role_findings = role_findings.copy()
    role_findings.insert(0, "Dateirolle", role)
    all_findings.append(role_findings)

summary = pd.concat(summary_parts, ignore_index=True) if summary_parts else pd.DataFrame()
findings = pd.concat(all_findings, ignore_index=True) if all_findings else pd.DataFrame()

st.subheader("Prüfergebnis")
col1, col2, col3 = st.columns(3)
col1.metric("Erkannte Konten", summary["Konto"].nunique() if not summary.empty else 0)
col2.metric("Prüfhinsweise", len(findings))
crit = findings["Ampel"].astype(str).str.contains("🔴", regex=False).sum() if "Ampel" in findings else 0
col3.metric("Kritische Hinweise", int(crit))

st.subheader("Kontenzusammenfassung")
if summary.empty:
    st.warning("Keine Konten erkannt.")
else:
    st.dataframe(summary, width="stretch", hide_index=True)

st.subheader("Fehler- und Prüfhinweise")
st.dataframe(findings, width="stretch", hide_index=True)

st.subheader("PRÜFBERICHT-ZUSAMMENFASSUNG")
scores = [value for value in summary["Score"] .dropna().unique()] if "Score" in summary else []
score = int(min(scores)) if scores else 0
if crit:
    decision = "NICHT FREIGEBEN"
elif score >= 85:
    decision = "FREIGEBEN"
elif score >= 65:
    decision = "FREIGABE MIT VORBEHALT"
else:
    decision = "NICHT FREIGEBEN"

st.markdown(f"**Gesamtscore:** {score}/100")
st.markdown(f"**Freigabeentscheid:** {decision}")
st.markdown("**Hinweis:** Automatischer Score, keine fachliche oder rechtliche Schlussfolgerung.")

buffer = __import__("io").BytesIO()
with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
    summary.to_excel(writer, sheet_name="Konten", index=False)
    findings.to_excel(writer, sheet_name="Hinweise", index=False)
    all_data.to_excel(writer, sheet_name="Daten", index=False)

st.download_button(
    "Prüfbericht als Excel herunterladen",
    data=buffer.getvalue(),
    file_name="nk_pruefbericht.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
