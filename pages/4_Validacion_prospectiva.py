"""Comparación prospectiva de matrices de marcadores EDGE V2."""
import os, json
import pandas as pd
import streamlit as st
from live_data import _read_file

st.set_page_config(page_title="EDGE V2 | Validación prospectiva", page_icon="🧪", layout="wide")
st.markdown("""
<style>
.block-container{padding-top:1rem!important;padding-bottom:1rem!important;max-width:1450px}
html,body,[class*="css"]{font-size:13px!important}
h1{font-size:1.35rem!important} h2{font-size:1.08rem!important}
p,label,[data-testid="stCaptionContainer"]{font-size:.82rem!important}
[data-testid="stMetricValue"]{font-size:1.05rem!important}
@media(max-width:700px){.block-container{padding-left:.6rem!important;padding-right:.6rem!important}}
</style>
""",unsafe_allow_html=True)
st.title("🧪 Validación prospectiva")
st.caption("Pronósticos guardados antes del inicio. Las probabilidades se conservan; el resultado se incorpora después del final confirmado.")

def setting(name):
    value=os.getenv(name)
    if value:return value
    try:return st.secrets.get(name)
    except Exception:return None

branch=setting("GITHUB_BRANCH") or "edge-v2-development"
if branch!="edge-v2-development":
    st.error("Protección activa: esta sección solo consulta edge-v2-development.")
    st.stop()
token=setting("GITHUB_TOKEN")
try:
    content=_read_file("data/football_prospective_validation.csv",token,branch)
except Exception as exc:
    st.error(f"No se pudo recuperar el registro: {exc}")
    st.stop()
if not content:
    st.info("El registro prospectivo aún no contiene snapshots. Se poblará con la siguiente sincronización de EDGE V2.")
    st.stop()
rows=[r for r in __import__("csv").DictReader(__import__("io").StringIO(content)) if r.get("record_key")]
df=pd.DataFrame(rows)
if df.empty:
    st.info("Todavía no hay snapshots registrados.")
    st.stop()
df["kickoff_utc"]=pd.to_datetime(df["kickoff_utc"],utc=True,errors="coerce")
df["generated_at_utc"]=pd.to_datetime(df["generated_at_utc"],utc=True,errors="coerce")
evaluated=df[df["snapshot_status"]=="EVALUATED"].copy()
pending=df[df["snapshot_status"]=="PENDING"].copy()
a,b,c=st.columns(3)
a.metric("Snapshots registrados",f"{len(df):,}")
b.metric("Partidos evaluados",f"{evaluated['fixture_record_key'].nunique():,}")
c.metric("Pendientes",f"{pending['fixture_record_key'].nunique():,}")
st.caption("Cada partido genera tres candidatos: Poisson original, dos bandas y temperatura multiobjetivo. Todos los mercados de cada candidato proceden de una misma matriz conjunta. El selector estable por familias queda fuera porque no garantiza coherencia cruzada.")
labels={"poisson_raw":"Poisson original","two_band":"Dos bandas (2.60 / 1.60)","multiobjective":"Multiobjetivo (1.45)"}
if evaluated.empty:
    st.info("Los primeros resultados se mostrarán cuando terminen partidos con snapshots prepartido.")
else:
    metric_rows=[]
    for model,group in evaluated.groupby("model_id"):
        ll=[]; brier=[]; btts_ll=[]; over_ll=[]
        for _,r in group.iterrows():
            try:
                p=json.loads(r["probabilities_json"]); hg=int(r["actual_home_score"]); ag=int(r["actual_away_score"])
                y=0 if hg>ag else 1 if hg==ag else 2
                vec=[max(1e-15,float(x)) for x in p["1x2"]]
                ll.append(-__import__("math").log(vec[y]))
                target=[1.0,0.0,0.0] if y==0 else [0.0,1.0,0.0] if y==1 else [0.0,0.0,1.0]
                brier.append(sum((vec[i]-target[i])**2 for i in range(3)))
                yes=hg>0 and ag>0; pb=min(1-1e-15,max(1e-15,float(p["btts_yes"])))
                btts_ll.append(-__import__("math").log(pb if yes else 1-pb))
                over=hg+ag>=3; po=min(1-1e-15,max(1e-15,float(p["over_2_5"])))
                over_ll.append(-__import__("math").log(po if over else 1-po))
            except Exception:continue
        n=len(ll)
        if n:metric_rows.append({"Modelo":labels.get(model,model),"N":n,"Log loss 1X2":sum(ll)/n,"Brier 1X2":sum(brier)/n,"Log loss BTTS":sum(btts_ll)/n,"Log loss Over 2.5":sum(over_ll)/n})
    if metric_rows:
        st.subheader("Comparación sobre partidos emparejados")
        st.dataframe(pd.DataFrame(metric_rows).sort_values("Log loss 1X2"),use_container_width=True,hide_index=True)
        st.caption("Menor Log loss y Brier es mejor. Las cifras son descriptivas; no implican superioridad estadística ni rentabilidad.")
st.subheader("Últimos snapshots")
view=df.sort_values("kickoff_utc",ascending=False).copy()
view["Partido"]=view["home_team"]+" vs "+view["away_team"]
view["Modelo"]=view["model_id"].map(labels)
st.dataframe(view[["kickoff_utc","Partido","Modelo","snapshot_status","generated_at_utc"]].head(100),use_container_width=True,hide_index=True)
st.warning("Solo se incluyen snapshots con hora de generación anterior al kickoff. Las variantes son experimentales y no sustituyen los pronósticos visibles en la app.")
