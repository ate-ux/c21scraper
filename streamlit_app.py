from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from app.main import ScrapeRequest, scrape_page

st.set_page_config(
    page_title="Century 21 Scraper — ATEBA Joseph",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- STYLE CSS ---
st.markdown(
    """
    <style>
    :root { --ink: #10263b; --coral: #e95146; --cream: #f5f1e9; }
    .stApp { background: #f5f1e9; color: #10263b; }
    [data-testid="stSidebar"] { background: #10263b; }
    [data-testid="stSidebar"] * { color: #f5f1e9 !important; }
    h1, h2, h3 { color: #10263b; }
    .hero { padding: 2rem 0 1rem; border-bottom: 1px solid #ded9cf; margin-bottom: 1.5rem; }
    .eyebrow { color: #e95146; font-size: .75rem; font-weight: 800; letter-spacing: .18em; text-transform: uppercase; }
    .hero h1 { font-family: Georgia, serif; font-size: clamp(2.8rem, 6vw, 5.5rem); font-weight: 400; letter-spacing: -.06em; line-height: .9; margin: .7rem 0 1.1rem; }
    .hero h1 em { color: #e95146; }
    .hero p { color: #536576; max-width: 620px; font-size: 1.05rem; line-height: 1.6; }
    .stButton > button, .stDownloadButton > button { background: #e95146; color: white; border: 0; border-radius: 0; font-weight: 700; }
    .stButton > button:hover, .stDownloadButton > button:hover { background: #c93c34; color: white; }
    [data-testid="stMetric"] { background: #10263b; padding: 1rem; border-radius: 0; }
    [data-testid="stMetricLabel"], [data-testid="stMetricValue"] { color: white !important; }
    .source-note { color: #536576; font-size: .8rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

if "data" not in st.session_state:
    st.session_state.data = None
if "source" not in st.session_state:
    st.session_state.source = ""

# --- BARRE LATÉRALE ---
with st.sidebar:
    st.markdown("## C21 DATA LAB")
    st.caption("ISSEA / ISE3 — Web Scraping 2026")
    st.markdown("---")
    
    st.markdown("### ATEBA Joseph")
    st.caption("dit **le full stack**")
    
    st.markdown("---")
    st.markdown("### À propos")
    st.write("Cette application transforme une page Century 21 en dataframe pandas exploitable.")
    st.info("Utilise uniquement des pages et des données conformément aux conditions d’utilisation du site source.")

# --- EN-TÊTE ---
st.markdown(
    '<div class="hero"><div class="eyebrow">TP — Données immobilières</div><h1>Les annonces,<br><em>enfin lisibles.</em></h1><p>Colle une page Century 21, récupère les propriétés dans un dataframe propre et explore les indicateurs en quelques secondes.</p></div>',
    unsafe_allow_html=True,
)

# --- SOURCE ---
st.markdown("### 01 · Source à analyser")

mode = st.radio(
    "Mode d'extraction",
    ["Fichier HTML sauvegardé (recommandé)", "URL live (peut échouer sur C21)"],
    horizontal=True,
    help="Century 21 est une SPA : un GET direct renvoie une page vide. Le mode fichier contourne ce problème.",
)

uploaded = None
url = ""

if mode.startswith("Fichier"):
    uploaded = st.file_uploader(
        "Charge un fichier .html sauvegardé depuis ton navigateur (Ctrl+S → Page web complète)",
        type=["html", "htm"],
    )
else:
    url = st.text_input(
        "URL de la page Century 21",
        value="https://www.century21.com/real-estate/santa-clara-ca/LCCASANTACLARA/?areas=CCASANJOSE",
    )

submitted = st.button("Lancer l’extraction ↗", use_container_width=True, type="primary")

if submitted:
    try:
        if uploaded is not None:
            html_text = uploaded.read().decode("utf-8", errors="replace")
            with st.spinner("Extraction depuis le fichier HTML…"):
                dataframe, metadata = scrape_page(url="file://uploaded", html_text=html_text)
        else:
            validated_url = ScrapeRequest(url=url).url
            with st.spinner("Connexion à la page et extraction…"):
                dataframe, metadata = scrape_page(validated_url)
        
        st.session_state.data = dataframe
        st.session_state.source = metadata["source"]
        st.success(f"Extraction terminée : {len(dataframe)} annonce(s) trouvée(s).")
    except Exception as exc:
        st.error(str(exc))

if st.session_state.data is None:
    st.info("Le résultat apparaîtra ici après l’extraction.")
    st.stop()

df: pd.DataFrame = st.session_state.data.copy()

# --- RÉSULTATS ---
st.markdown("### 02 · Résultats")
st.markdown(f'<p class="source-note">{len(df)} lignes · source finale : {st.session_state.source}</p>', unsafe_allow_html=True)

# Métriques
prices = pd.to_numeric(df["Price numeric"], errors="coerce").dropna()
areas = pd.to_numeric(df["Area (sq-ft)"], errors="coerce").dropna()

metric_cols = st.columns(4)
metric_cols[0].metric("Annonces", f"{len(df):,}")
metric_cols[1].metric("Prix moyen", f"${prices.mean():,.0f}" if not prices.empty else "—")
metric_cols[2].metric("Prix médian", f"${prices.median():,.0f}" if not prices.empty else "—")
metric_cols[3].metric("Surface moyenne", f"{areas.mean():,.0f} ft²" if not areas.empty else "—")

# Filtres
st.markdown("#### Filtrer le dataframe")
filter_cols = st.columns([2, 1, 1, 1, 1])
query = filter_cols[0].text_input("Adresse ou localité", placeholder="Santa Clara")
min_price = filter_cols[1].number_input("Prix minimum", min_value=0, value=0, step=50_000)
max_price = filter_cols[2].number_input("Prix maximum", min_value=0, value=0, step=50_000, help="0 = sans maximum")
min_beds = filter_cols[3].number_input("Chambres min.", min_value=0, value=0, step=1)
statuses = sorted(df["Status"].dropna().astype(str).unique().tolist())
status = filter_cols[4].selectbox("Statut", ["Tous"] + statuses)

filtered = df.copy()
if query:
    mask = (filtered["Address"].fillna("").astype(str) + " " + filtered["Locality"].fillna("").astype(str)).str.contains(query, case=False, na=False)
    filtered = filtered[mask]
    
prices_num = pd.to_numeric(filtered["Price numeric"], errors="coerce")
beds_num = pd.to_numeric(filtered["Beds"], errors="coerce")

if min_price:
    filtered = filtered[prices_num.fillna(-1) >= min_price]
if max_price:
    filtered = filtered[prices_num.fillna(float("inf")) <= max_price]
if min_beds:
    filtered = filtered[beds_num.fillna(-1) >= min_beds]
if status != "Tous":
    filtered = filtered[filtered["Status"].fillna("") == status]

st.caption(f"{len(filtered)} annonce(s) après filtrage")

# --- ONGLETS (Tableau, Carte, Statistiques) ---
tab_tableau, tab_carte, tab_stats = st.tabs(["📋 Tableau des données", "🗺️ Carte Géographique", "📊 Analyses Statistiques"])

with tab_tableau:
    display_columns = ["Price", "Address", "Locality", "Beds", "Baths", "Area (sq-ft)", "Status", "Listing URL"]
    st.dataframe(filtered[display_columns], use_container_width=True, hide_index=True, column_config={"Listing URL": st.column_config.LinkColumn("Annonce", display_text="Ouvrir ↗")})
    
    csv = filtered.to_csv(index=False).encode("utf-8-sig")
    st.download_button("Télécharger le CSV ↓", data=csv, file_name="century21-properties.csv", mime="text/csv", use_container_width=True)

with tab_carte:
    st.markdown("**Visualisation géographique des biens**")
    st.info("Les coordonnées GPS exactes n'étant pas dans le HTML de base, une légère dispersion est générée autour du centre-ville (Santa Clara) pour la démonstration.")
    
    if not filtered.empty:
        map_data = pd.DataFrame({
            "lat": 37.3541 + np.random.normal(0, 0.02, len(filtered)),
            "lon": -121.9552 + np.random.normal(0, 0.02, len(filtered))
        })
        st.map(map_data, zoom=11)
    else:
        st.warning("Aucune donnée à afficher sur la carte.")

with tab_stats:
    st.markdown("**Distribution des prix et surfaces**")
    col_chart1, col_chart2 = st.columns(2)
    
    with col_chart1:
        st.markdown("Prix des biens ($)")
        st.bar_chart(prices)
        
    with col_chart2:
        st.markdown("Relation Prix / Surface")
        scatter_data = pd.DataFrame({
            "Surface (sq-ft)": areas,
            "Prix ($)": prices
        }).dropna()
        st.scatter_chart(scatter_data, x="Surface (sq-ft)", y="Prix ($)")

st.markdown("---")
st.caption("Application développée par ATEBA Joseph dit le full stack — ISSEA ISE3 2026")