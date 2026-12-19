"""Comparador de pronósticos y evaluación prospectiva de EDGE V2."""
import os, csv, io, json, math
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from live_data import _read_file
from prospective_validation import _matrix as build_model_matrix
from joint_scoreline_calibration import derive_markets

st.set_page_config(page_title="EDGE V2 | Comparador prospectivo", page_icon="🧪", layout="wide")
st.markdown("""
<style>
.block-container{padding-top:.8rem!important;padding-bottom:1rem!important;max-width:1500px}
html,body,[class*="css"]{font-size:13px!important}
h1{font-size:1.35rem!important} h2{font-size:1.08rem!important} h3{font-size:.96rem!important}
p,label,[data-testid="stCaptionContainer"]{font-size:.82rem!important}
[data-testid="stMetricValue"]{font-size:1.05rem!important}
@media(max-width:700px){.block-container{padding-left:.55rem!important;padding-right:.55rem!important}}
</style>
""",unsafe_allow_html=True)
st.title("🧪 Comparador de pronósticos")
st.caption("Tres modelos calculados sobre los mismos partidos. Las probabilidades quedan congeladas antes del kickoff y se evalúan al confirmarse el resultado.")

def setting(name):
    value=os.getenv(name)
    if value:return value
    try:return st.secrets.get(name)
    except Exception:return None

branch=setting("EDGE_GITHUB_BRANCH") or setting("GITHUB_BRANCH") or "edge-v2-development"
if branch!="edge-v2-development":
    st.error("Protección activa: esta sección solo consulta edge-v2-development.")
    st.stop()
token=setting("GITHUB_TOKEN")
if not token:
    st.error("Falta GITHUB_TOKEN en la configuración de la aplicación.")
    st.stop()
try:
    content=_read_file("data/football_prospective_validation.csv",token,branch)
except Exception as exc:
    st.error(f"No se pudo recuperar el registro prospectivo: {exc}")
    st.stop()
if not content:
    st.info("Todavía no hay snapshots. La siguiente sincronización de partidos elegibles los generará.")
    st.stop()

df=pd.DataFrame([r for r in csv.DictReader(io.StringIO(content)) if r.get("record_key")])
if df.empty:
    st.info("Todavía no hay pronósticos prospectivos.")
    st.stop()
for col in ("kickoff_utc","generated_at_utc"):
    df[col]=pd.to_datetime(df[col],utc=True,errors="coerce")
df["probabilities"] = df["probabilities_json"].apply(lambda x: json.loads(x) if x else {})
df["fixture_label"]=df["home_team"].astype(str)+" vs "+df["away_team"].astype(str)
labels={"poisson_raw":"Poisson original","two_band":"Dos bandas (T baja 2.60 / T alta 1.60)","multiobjective":"Multiobjetivo (T 1.45)"}
df["model_label"]=df["model_id"].map(labels).fillna(df["model_id"])
fixtures=df.sort_values("kickoff_utc").drop_duplicates("fixture_record_key")
pending=df[df["snapshot_status"]=="PENDING"]
evaluated=df[df["snapshot_status"]=="EVALUATED"]
m1,m2,m3,m4=st.columns(4)
m1.metric("Partidos registrados",f"{fixtures['fixture_record_key'].nunique():,}")
m2.metric("Snapshots",f"{len(df):,}")
m3.metric("Pendientes",f"{pending['fixture_record_key'].nunique():,}")
m4.metric("Evaluados",f"{evaluated['fixture_record_key'].nunique():,}")
st.caption("Los tres candidatos son: Poisson original, Dos bandas y Multiobjetivo. Cada candidato deriva todos sus mercados de una sola matriz conjunta; no se mezclan probabilidades de calibradores distintos.")

def pct(x):
    try:return f"{100*float(x):.1f}%"
    except (TypeError,ValueError):return "—"
def market_rows(p):
    """Devuelve todas las selecciones disponibles, tolerando el esquema actual y el futuro."""
    rows=[]
    x=p.get("1x2",[])
    if len(x)==3:
        rows += [("1X2","Local",x[0]),("1X2","Empate",x[1]),("1X2","Visitante",x[2])]
    for key,val in p.get("double_chance",{}).items():
        rows.append(("Doble oportunidad",key,val))

    # DNB se expresa condicionado a que el partido no termine empatado.
    if p.get("dnb_home_decisive") is not None:
        home_dnb=float(p["dnb_home_decisive"])
        rows += [("Empate no acción","Local",home_dnb),
                 ("Empate no acción","Visitante",1.0-home_dnb)]

    # El ledger actual guarda Over/Under 2.5 como claves planas; también
    # aceptamos el diccionario total_goals para futuras líneas.
    totals=p.get("total_goals",{})
    lines=set(totals.keys())
    for key in p:
        for prefix in ("over_","under_"):
            if key.startswith(prefix):
                lines.add(key[len(prefix):].replace("_","."))
    for line in sorted(lines,key=lambda z:float(z)):
        nested=totals.get(line,{})
        over=p.get(f"over_{line.replace('.','_')}",nested.get("over"))
        under=p.get(f"under_{line.replace('.','_')}",nested.get("under"))
        if over is not None: rows.append((f"Total goles {line}","Over gana",over))
        if under is not None: rows.append((f"Total goles {line}","Under gana",under))
        push=nested.get("push")
        if push is not None and float(line).is_integer():
            rows.append((f"Total goles {line}","Push / devolución",push))

    if p.get("btts_yes") is not None:
        yes=float(p["btts_yes"])
        rows += [("Ambos anotan","Sí",yes),("Ambos anotan","No",1.0-yes)]

    for side,name in (("home","Local"),("away","Visitante")):
        team_lines=p.get("team_goals",{}).get(side,{})
        for line in sorted(team_lines,key=lambda z:float(z)):
            val=team_lines[line]
            if val.get("over") is not None:
                rows.append((f"Goles {name} {line}","Over gana",val["over"]))
            if val.get("under") is not None:
                rows.append((f"Goles {name} {line}","Under gana",val["under"]))
            if val.get("push") is not None and float(line).is_integer():
                rows.append((f"Goles {name} {line}","Push / devolución",val["push"]))

    for key,val in p.get("winning_margin",{}).items():
        rows.append(("Margen de victoria",key,val))
    return rows

st.subheader("Pronósticos por partido")
available=fixtures[fixtures["kickoff_utc"].notna()].copy()
if available.empty:
    st.info("No hay partidos con fecha válida en el registro.")
else:
    available["date_label"]=available["kickoff_utc"].dt.tz_convert("America/Mexico_City").dt.strftime("%d/%m/%Y")
    date_options=sorted(available["date_label"].unique())
    today_mx=datetime.now(ZoneInfo("America/Mexico_City")).strftime("%d/%m/%Y")
    future_dates=[d for d in date_options if datetime.strptime(d,"%d/%m/%Y") >= datetime.strptime(today_mx,"%d/%m/%Y")]
    default_date=future_dates[0] if future_dates else date_options[0]
    selected_date=st.selectbox("Fecha del partido (hora de México)",date_options,index=date_options.index(default_date))
    day=available[available["date_label"]==selected_date]
    choices={f"{r.fixture_label} · {r.kickoff_utc.tz_convert('America/Mexico_City').strftime('%H:%M')}":r.fixture_record_key for r in day.itertuples()}
    selected_label=st.selectbox("Partido",list(choices.keys()))
    fixture_key=choices[selected_label]
    match=df[df["fixture_record_key"]==fixture_key].sort_values("model_id")
    if not match.empty:
        first=match.iloc[0]
        kickoff=first["kickoff_utc"].tz_convert("America/Mexico_City").strftime("%d/%m/%Y %H:%M")
        st.markdown(f"**{first['competition']}** · {first['home_team']} vs {first['away_team']}  ")
        st.caption(f"Inicio programado: {kickoff} · Snapshot generado: {first['generated_at_utc'].tz_convert('America/Mexico_City').strftime('%d/%m/%Y %H:%M')} · Estado: {first['snapshot_status']}")
        model_order=("poisson_raw","two_band","multiobjective")
        model_prob_columns={
            "poisson_raw":"Poisson original",
            "two_band":"Dos bandas",
            "multiobjective":"Multiobjetivo",
        }
        # Unificar mercados/selecciones y alinear las probabilidades de los tres modelos.
        wide={}
        for model_id in model_order:
            subset=match[match["model_id"]==model_id]
            if subset.empty:
                continue
            snapshot=subset.iloc[0]
            p=dict(snapshot["probabilities"])
            # Los snapshots antiguos no almacenaban toda la escalera. La
            # reconstruimos con la matriz exacta del modelo y sus lambdas
            # congeladas; no se reescriben las probabilidades originales.
            frozen_matrix=build_model_matrix(
                float(snapshot["home_lambda"]),
                float(snapshot["away_lambda"]),
                model_id,
            )
            expanded=derive_markets(frozen_matrix.tolist())
            p["total_goals"]=expanded["total_goals"]
            p["team_goals"]=expanded["team_goals"]
            for market,selection,probability in market_rows(p):
                key=(market,selection)
                wide.setdefault(key,{"Mercado":market,"Selección":selection})
                wide[key][model_prob_columns[model_id]]=pct(probability)
        columns=["Mercado","Selección"]+[model_prob_columns[m] for m in model_order]
        comparison=pd.DataFrame(list(wide.values())).reindex(columns=columns)
        st.markdown("**Comparación directa de probabilidades**")
        st.caption("Incluye líneas Over/Under de 0.5 a 7.5 y Push en líneas enteras. Las líneas se reconstruyen desde las lambdas congeladas de cada modelo; no se modifican los snapshots originales.")
        st.dataframe(comparison,use_container_width=True,hide_index=True,height=760)
        lambdas=[]
        for model_id in model_order:
            subset=match[match["model_id"]==model_id]
            if not subset.empty:
                r=subset.iloc[0]
                lambdas.append(f"{labels[model_id]}: λ local {float(r['home_lambda']):.2f} · λ visitante {float(r['away_lambda']):.2f}")
        st.caption(" | ".join(lambdas))

        # Simulacros persistentes: cinco columnas por ciclo y archivo histórico.
        st.divider()
        st.markdown("**Simulación de posibles futuros**")
        st.caption("Cada ejecución usa una semilla distinta. Se guardan hasta cinco simulacros comparables; al sexto, el ciclo anterior se archiva y comienza uno nuevo.")
        from prospective_validation import _matrix as build_model_matrix
        from football_simulation import simulate_scoreline_matrix
        from joint_scoreline_calibration import derive_markets
        from simulation_runs import (
            append_simulation_run, load_simulation_runs, next_run_position,
            save_simulation_runs,
        )
        import hashlib
        from datetime import timezone

        simulation_model = st.selectbox(
            "Modelo para simular",
            model_order,
            format_func=lambda value: labels[value],
            key="prospective_simulation_model",
        )
        simulation_count = st.select_slider(
            "Número de partidos hipotéticos por ejecución",
            options=[10000, 25000, 50000, 100000, 250000],
            value=100000,
            format_func=lambda value: f"{value:,}",
            key="prospective_simulation_count",
        )
        selected_snapshot = match[match["model_id"] == simulation_model]
        session_key = f"{fixture_key}|{simulation_model}|{int(simulation_count)}"
        runs_document = {"schema_version": 1, "sessions": {}}
        runs_sha = None
        try:
            runs_document, runs_sha = load_simulation_runs(token, branch)
        except Exception as exc:
            st.error(f"No se pudo consultar el historial persistente de simulacros: {exc}")

        if st.button("Ejecutar simulación", key="run_prospective_simulation", use_container_width=True):
            if selected_snapshot.empty:
                st.error("No existe snapshot para el modelo seleccionado.")
            else:
                try:
                    # Volver a leer justo antes de guardar para evitar trabajar con una tabla obsoleta.
                    runs_document, runs_sha = load_simulation_runs(token, branch)
                    cycle, run_number = next_run_position(runs_document, session_key)
                    snapshot = selected_snapshot.iloc[0]
                    model_matrix = build_model_matrix(
                        float(snapshot["home_lambda"]),
                        float(snapshot["away_lambda"]),
                        simulation_model,
                    )
                    matrix_rows = [
                        {"home": home_goals, "away": away_goals, "probability": float(model_matrix[home_goals, away_goals])}
                        for home_goals in range(model_matrix.shape[0])
                        for away_goals in range(model_matrix.shape[1])
                    ]
                    seed_text = f"{session_key}|cycle={cycle}|run={run_number}|EDGE-MC-v2"
                    seed = int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:8], 16)
                    result = simulate_scoreline_matrix(
                        matrix_rows,
                        simulations=int(simulation_count),
                        seed=seed,
                    )
                    counts_matrix = [[0.0 for _ in range(model_matrix.shape[1])] for _ in range(model_matrix.shape[0])]
                    for score, frequency in result["monte_carlo"]["scoreline_frequencies"].items():
                        home_goals, away_goals = (int(value) for value in score.split("-"))
                        counts_matrix[home_goals][away_goals] = float(frequency["count"]) / int(simulation_count)
                    sampled_markets = derive_markets(counts_matrix)
                    run_record = {
                        "created_at_utc": datetime.now(timezone.utc).isoformat(),
                        "simulations": int(simulation_count),
                        "seed": seed,
                        "exact_summary": result["exact"],
                        "monte_carlo_markets": sampled_markets,
                        "scoreline_frequencies": result["monte_carlo"]["scoreline_frequencies"],
                        "top_scorelines": result["monte_carlo"]["top_scorelines"],
                        "average_home_goals": result["monte_carlo"]["average_home_goals"],
                        "average_away_goals": result["monte_carlo"]["average_away_goals"],
                        "average_total_goals": result["monte_carlo"]["average_total_goals"],
                    }
                    updated_document = append_simulation_run(runs_document, session_key, run_record)
                    save_simulation_runs(updated_document, token, runs_sha, branch)
                    runs_document = updated_document
                    st.success(f"Simulacro {run_number} de 5 guardado · ciclo {cycle}.")
                except Exception as exc:
                    st.error(f"No se pudo ejecutar y guardar el simulacro: {exc}")

        session = runs_document.get("sessions", {}).get(session_key, {})
        saved_runs = session.get("runs", [])
        current_cycle = int(session.get("cycle", 1))
        st.caption(f"Ciclo actual: {current_cycle} · Ejecuciones guardadas: {len(saved_runs)} de 5")
        if selected_snapshot.empty:
            st.warning("No hay snapshot para el modelo seleccionado.")
        elif saved_runs:
            snapshot = selected_snapshot.iloc[0]
            frozen_matrix = build_model_matrix(
                float(snapshot["home_lambda"]),
                float(snapshot["away_lambda"]),
                simulation_model,
            )
            exact_markets = derive_markets(frozen_matrix.tolist())
            exact_rows = market_rows(exact_markets)
            comparison_rows = {}
            for market, selection, probability in exact_rows:
                comparison_rows[(market, selection)] = {
                    "Mercado": market, "Selección": selection,
                    "Probabilidad exacta": pct(probability),
                }
            for run in saved_runs:
                run_label = f"Simulacro {run['run_number']}"
                for market, selection, probability in market_rows(run.get("monte_carlo_markets", {})):
                    key = (market, selection)
                    comparison_rows.setdefault(key, {"Mercado": market, "Selección": selection, "Probabilidad exacta": "—"})
                    comparison_rows[key][run_label] = pct(probability)
            ordered_columns = ["Mercado", "Selección", "Probabilidad exacta"] + [
                f"Simulacro {number}" for number in range(1, 6)
            ]
            comparison_runs = pd.DataFrame(list(comparison_rows.values())).reindex(columns=ordered_columns)
            st.markdown("**Comparación de todos los mercados: modelo exacto vs. cinco simulacros**")
            st.dataframe(comparison_runs, use_container_width=True, hide_index=True, height=560)

            score_rows = []
            exact_scores = sorted(
                [(float(frozen_matrix[h, a]), h, a) for h in range(frozen_matrix.shape[0]) for a in range(frozen_matrix.shape[1])],
                reverse=True,
            )[:10]
            for probability, home_goals, away_goals in exact_scores:
                row = {
                    "Marcador": f"{home_goals}–{away_goals}",
                    "Probabilidad exacta": pct(probability),
                }
                score_key = f"{home_goals}-{away_goals}"
                for run in saved_runs:
                    run_label = f"Simulacro {run['run_number']}"
                    sample = run.get("scoreline_frequencies", {}).get(score_key, {})
                    row[run_label] = f"{pct(sample.get('frequency', 0.0))} ({sample.get('count', 0):,})"
                score_rows.append(row)
            st.markdown("**Diez marcadores más probables y frecuencia observada en cada simulacro**")
            st.dataframe(pd.DataFrame(score_rows), use_container_width=True, hide_index=True)

            expected_home = sum(h * float(frozen_matrix[h, :].sum()) for h in range(frozen_matrix.shape[0]))
            expected_away = sum(a * float(frozen_matrix[:, a].sum()) for a in range(frozen_matrix.shape[1]))
            summary_rows = [{
                "Medida": "Goles esperados local", "Exacto": f"{expected_home:.3f}",
            }, {
                "Medida": "Goles esperados visitante", "Exacto": f"{expected_away:.3f}",
            }, {
                "Medida": "Goles esperados totales", "Exacto": f"{expected_home + expected_away:.3f}",
            }]
            for run in saved_runs:
                summary_rows[0][f"Simulacro {run['run_number']}"] = f"{float(run['average_home_goals']):.3f}"
                summary_rows[1][f"Simulacro {run['run_number']}"] = f"{float(run['average_away_goals']):.3f}"
                summary_rows[2][f"Simulacro {run['run_number']}"] = f"{float(run['average_total_goals']):.3f}"
            st.markdown("**Goles esperados: comparación de las cinco ejecuciones**")
            st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

            run_meta = pd.DataFrame([{
                "Ejecución": f"Simulacro {run['run_number']}",
                "Simulaciones": f"{int(run['simulations']):,}",
                "Semilla": run["seed"],
                "Fecha UTC": run["created_at_utc"],
            } for run in saved_runs])
            with st.expander("Detalles y trazabilidad de cada simulacro"):
                st.dataframe(run_meta, use_container_width=True, hide_index=True)
                st.caption("Las probabilidades exactas son deterministas. Las columnas de simulacro son frecuencias muestrales; sus diferencias reflejan variación Monte Carlo, no cambios del modelo.")
        else:
            st.info("Todavía no hay simulacros guardados para este partido, modelo y tamaño de muestra.")

        if session.get("archives"):
            st.markdown("**Historial de ciclos anteriores**")
            for archive in reversed(session["archives"]):
                archived_runs = archive.get("runs", [])
                with st.expander(f"Ciclo {archive.get('cycle')} · {len(archived_runs)} simulacros · archivado {archive.get('archived_at_utc', '')[:10]}"):
                    archived_rows = {}
                    for market, selection, probability in exact_rows:
                        archived_rows[(market, selection)] = {
                            "Mercado": market, "Selección": selection,
                            "Probabilidad exacta": pct(probability),
                        }
                    for run in archived_runs:
                        run_label = f"Simulacro {run['run_number']}"
                        for market, selection, probability in market_rows(run.get("monte_carlo_markets", {})):
                            key = (market, selection)
                            archived_rows.setdefault(key, {"Mercado": market, "Selección": selection, "Probabilidad exacta": "—"})
                            archived_rows[key][run_label] = pct(probability)
                    archived_columns = ["Mercado", "Selección", "Probabilidad exacta"] + [
                        f"Simulacro {number}" for number in range(1, 6)
                    ]
                    st.dataframe(
                        pd.DataFrame(list(archived_rows.values())).reindex(columns=archived_columns),
                        use_container_width=True, hide_index=True, height=500,
                    )
                    archived_scores = []
                    for probability, home_goals, away_goals in exact_scores:
                        score_key = f"{home_goals}-{away_goals}"
                        row = {"Marcador": f"{home_goals}–{away_goals}", "Probabilidad exacta": pct(probability)}
                        for run in archived_runs:
                            run_label = f"Simulacro {run['run_number']}"
                            sample = run.get("scoreline_frequencies", {}).get(score_key, {})
                            row[run_label] = f"{pct(sample.get('frequency', 0.0))} ({sample.get('count', 0):,})"
                        archived_scores.append(row)
                    st.markdown("Marcadores exactos frente a frecuencias de ese ciclo")
                    st.dataframe(pd.DataFrame(archived_scores), use_container_width=True, hide_index=True)
            st.caption("Los ciclos anteriores se conservan íntegros. El sexto simulacro inicia una tabla nueva sin borrar resultados previos.")
        if first["snapshot_status"]=="EVALUATED":
            st.success(f"Resultado confirmado: {first['actual_home_score']}–{first['actual_away_score']}")
        elif first["snapshot_status"]=="VOID":
            st.warning("Partido anulado o reprogramado; no se puntúa.")
        else:
            st.info("Pronóstico pendiente. Las probabilidades ya están congeladas y no cambiarán al llegar el resultado.")

st.divider()
st.subheader("Medición de resultados")
if evaluated.empty:
    st.info("Aún no hay partidos terminados con snapshots prospectivos. La comparación estadística aparecerá conforme se confirmen resultados.")
else:
    metric_rows=[]
    for model,group in evaluated.groupby("model_id"):
        ll=[]; brier=[]; btts_ll=[]; over_ll=[]
        for _,r in group.iterrows():
            try:
                p=r["probabilities"]; hg=int(r["actual_home_score"]); ag=int(r["actual_away_score"])
                y=0 if hg>ag else 1 if hg==ag else 2
                vec=[max(1e-15,float(x)) for x in p["1x2"]]
                ll.append(-math.log(vec[y]))
                target=[1.,0.,0.] if y==0 else [0.,1.,0.] if y==1 else [0.,0.,1.]
                brier.append(sum((vec[i]-target[i])**2 for i in range(3)))
                yes=hg>0 and ag>0; pb=min(1-1e-15,max(1e-15,float(p["btts_yes"])))
                btts_ll.append(-math.log(pb if yes else 1-pb))
                over=hg+ag>=3; po=min(1-1e-15,max(1e-15,float(p["over_2_5"])))
                over_ll.append(-math.log(po if over else 1-po))
            except Exception:continue
        n=len(ll)
        if n:metric_rows.append({"Modelo":labels.get(model,model),"Partidos":n,"Log Loss 1X2":sum(ll)/n,"Brier 1X2":sum(brier)/n,"Log Loss ambos anotan":sum(btts_ll)/n,"Log Loss Over 2.5":sum(over_ll)/n})
    if metric_rows:
        st.dataframe(pd.DataFrame(metric_rows).sort_values("Log Loss 1X2"),use_container_width=True,hide_index=True)
        st.caption("Menor Log Loss y Brier es mejor. Los modelos se comparan con la misma muestra de partidos; no se interpreta una muestra pequeña como evidencia concluyente.")

with st.expander("Ver registro de partidos y estado de snapshots"):
    view=df.sort_values("kickoff_utc").copy()
    view["Partido"]=view["home_team"]+" vs "+view["away_team"]
    st.dataframe(view[["kickoff_utc","Partido","model_label","snapshot_status","generated_at_utc"]],use_container_width=True,hide_index=True)
st.warning("Esta pantalla es experimental y no reemplaza ni modifica los pronósticos principales de EDGE. Solo se evalúan snapshots generados antes del kickoff.")
