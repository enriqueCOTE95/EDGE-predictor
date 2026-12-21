"""Incremental sync for current, recent and upcoming matches.

This module is separate from the historical collector and never writes the
protected historical CSV or progress file.
"""
from __future__ import annotations
import base64, csv, io, json, os, sys
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo
import requests

from prediction_ledger import build_prediction_ledger
from featured_recommendations import build_featured_recommendations
from all_market_ledger import build_all_market_ledger
from prospective_validation import build_prospective_ledger

OWNER, REPO = "enriqueCOTE95", "EDGE-predictor"
BRANCH = os.getenv("EDGE_GITHUB_BRANCH", "edge-v2-development")
LIVE_PATH, STATE_PATH = "data/football_live_matches.csv", "data/football_sync_state.json"
PREDICTIONS_PATH = "data/football_predictions.csv"
FEATURED_PATH = "data/football_featured_recommendations.csv"
ALL_MARKETS_PATH = "data/football_all_market_predictions.csv"
PROSPECTIVE_PATH = "data/football_prospective_validation.csv"
HISTORY_PATH = "data/football_history.csv"
TIMEOUT = 30
MEXICO = ZoneInfo("America/Mexico_City")
FIELDS = ["record_key","source","source_match_id","sport","competition_id","competition",
"country","season","kickoff_utc","home_team_id","home_team","away_team_id","away_team",
"status","home_score","away_score","home_halftime_score","away_halftime_score","venue",
"source_updated_at","retrieved_at"]

def utc_now():
    return datetime.now(timezone.utc)

def date_window(today=None, lookback_days=30, future_days=10):
    today = today or utc_now().astimezone(MEXICO).date()
    return max(date(2026,12,4), today-timedelta(days=lookback_days)), today+timedelta(days=future_days)

def chunks(start, end, max_days=10):
    cursor=start
    while cursor<=end:
        block_end=min(end,cursor+timedelta(days=max_days-1))
        yield cursor,block_end
        cursor=block_end+timedelta(days=1)

def _gh_headers(token):
    return {"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json",
            "X-GitHub-Api-Version":"2022-11-28"}

def github_read(path,token):
    url=f"https://api.github.com/repos/{OWNER}/{REPO}/contents/{path}"
    headers=_gh_headers(token)
    r=requests.get(url,headers=headers,params={"ref":BRANCH},timeout=TIMEOUT)
    if r.status_code==404: return None,None
    r.raise_for_status()
    payload=r.json()
    content=payload.get("content") or ""
    encoding=payload.get("encoding")

    # GitHub may omit Base64 content for larger files and report encoding="none".
    # Retry the same branch/path using its raw media type instead of treating
    # an existing file as empty or failing the complete synchronization.
    if not content.strip() or encoding=="none":
        raw_headers=dict(headers)
        raw_headers["Accept"]="application/vnd.github.raw+json"
        raw=requests.get(url,headers=raw_headers,params={"ref":BRANCH},timeout=60)
        if raw.status_code!=200:
            raise RuntimeError(
                f"GitHub encontró {path}, pero falló la descarga raw: "
                f"HTTP {raw.status_code}"
            )
        return raw.content.decode("utf-8-sig"),payload.get("sha")

    try:
        decoded=base64.b64decode(content).decode("utf-8-sig")
    except Exception as exc:
        raise RuntimeError(f"No se pudo decodificar {path} como UTF-8 desde GitHub: {exc}") from exc
    return decoded,payload.get("sha")

def github_read_main_history(token):
    """Read-only access to the canonical historical CSV on main.

    V2 operational files remain on edge-v2-development; only the shared
    historical results source is read from main.
    """
    path = HISTORY_PATH
    url = f"https://api.github.com/repos/{OWNER}/{REPO}/contents/{path}"
    headers = _gh_headers(token)
    response = requests.get(url, headers=headers, params={"ref": "main"}, timeout=TIMEOUT)
    if response.status_code != 200:
        raise RuntimeError(
            f"No se pudo leer el histórico compartido de main: "
            f"HTTP {response.status_code} {response.text[:300]}"
        )
    payload = response.json()
    content = payload.get("content") or ""
    if not content.strip() or payload.get("encoding") == "none":
        raw_headers = dict(headers)
        raw_headers["Accept"] = "application/vnd.github.raw+json"
        raw = requests.get(url, headers=raw_headers, params={"ref": "main"}, timeout=60)
        raw.raise_for_status()
        return raw.content.decode("utf-8-sig"), payload.get("sha")
    try:
        return base64.b64decode(content).decode("utf-8-sig"), payload.get("sha")
    except Exception as exc:
        raise RuntimeError(f"El histórico de main no se pudo decodificar: {exc}") from exc

def github_write(path,content,token,sha,message):
    if BRANCH!="edge-v2-development":
        raise RuntimeError("Bloqueo de seguridad: live sync solo escribe en edge-v2-development.")
    url=f"https://api.github.com/repos/{OWNER}/{REPO}/contents/{path}"
    body={"message":message,"content":base64.b64encode(content.encode("utf-8")).decode("ascii"),"branch":BRANCH}
    if sha: body["sha"]=sha
    r=requests.put(url,headers=_gh_headers(token),json=body,timeout=TIMEOUT)
    if r.status_code not in (200,201):
        raise RuntimeError(f"No se pudo guardar {path}: HTTP {r.status_code} {r.text[:250]}")

def github_write_many(files,token,message):
    """Publish multiple files in one Git commit (atomic branch update)."""
    if BRANCH!="edge-v2-development":
        raise RuntimeError("Bloqueo de seguridad: live sync solo escribe en edge-v2-development.")
    api=f"https://api.github.com/repos/{OWNER}/{REPO}"
    headers=_gh_headers(token)
    ref=requests.get(f"{api}/git/ref/heads/{BRANCH}",headers=headers,timeout=TIMEOUT)
    ref.raise_for_status()
    parent_sha=ref.json()["object"]["sha"]
    parent=requests.get(f"{api}/git/commits/{parent_sha}",headers=headers,timeout=TIMEOUT)
    parent.raise_for_status()
    base_tree=parent.json()["tree"]["sha"]
    tree=[]
    for path,value in files.items():
        blob=requests.post(f"{api}/git/blobs",headers=headers,
            json={"content":value,"encoding":"utf-8"},timeout=TIMEOUT)
        blob.raise_for_status()
        tree.append({"path":path,"mode":"100644","type":"blob","sha":blob.json()["sha"]})
    created_tree=requests.post(f"{api}/git/trees",headers=headers,
        json={"base_tree":base_tree,"tree":tree},timeout=TIMEOUT)
    created_tree.raise_for_status()
    commit=requests.post(f"{api}/git/commits",headers=headers,
        json={"message":message,"tree":created_tree.json()["sha"],"parents":[parent_sha]},
        timeout=TIMEOUT)
    commit.raise_for_status()
    updated=requests.patch(f"{api}/git/refs/heads/{BRANCH}",headers=headers,
        json={"sha":commit.json()["sha"],"force":False},timeout=TIMEOUT)
    if updated.status_code not in (200,201):
        raise RuntimeError(
            "No se pudo publicar el commit atómico; la rama pudo cambiar durante "
            f"la sincronización. No se publicó ningún archivo. HTTP {updated.status_code}: "
            f"{updated.text[:250]}"
        )
    return commit.json()["sha"]

def read_csv_rows(content):
    if not content: return []
    return [{f:(row.get(f,"") or "") for f in FIELDS}
            for row in csv.DictReader(io.StringIO(content)) if row.get("record_key")]

def csv_text(rows):
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=FIELDS,extrasaction="ignore")
    writer.writeheader()
    for row in sorted(rows,key=lambda x:(str(x.get("kickoff_utc","")),str(x.get("sport","")),str(x.get("competition","")))):
        writer.writerow({f:row.get(f,"") for f in FIELDS})
    return out.getvalue()



HISTORY_FIELDS = [
    "ID partido", "Fecha UTC", "Competición", "Código competición",
    "ID equipo local", "Local", "ID equipo visitante", "Visitante",
    "Estado", "Goles local", "Goles visitante",
]
FINISHED_STATUSES = {"FINISHED", "FT", "AET", "PEN", "AOT", "AWD", "WO", "AWARDED"}


def _history_datetime(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _history_team_key(value):
    return " ".join(str(value or "").casefold().split())


def merge_prediction_history(history_csv, live_rows, now=None):
    """Combina histórico canónico y resultados recientes confirmados, sin escribir el CSV canónico."""
    now_dt = now or utc_now()
    if now_dt.tzinfo is None:
        raise ValueError("now debe incluir zona horaria.")
    now_dt = now_dt.astimezone(timezone.utc)

    raw_existing_rows = list(csv.DictReader(io.StringIO(history_csv or "")))
    if raw_existing_rows and any(field not in raw_existing_rows[0] for field in HISTORY_FIELDS):
        raise ValueError("El histórico canónico no contiene todas las columnas requeridas.")

    # Deduplica también dentro del histórico canónico: IDs diferentes pueden
    # representar el mismo encuentro cuando se fusionaron fuentes previamente.
    existing_rows = []
    fingerprints = set()
    duplicates_removed = 0
    for row in raw_existing_rows:
        stamp = _history_datetime(row.get("Fecha UTC"))
        fingerprint = (
            stamp.isoformat(),
            _history_team_key(row.get("Local")),
            _history_team_key(row.get("Visitante")),
        ) if stamp else None
        if fingerprint and fingerprint in fingerprints:
            duplicates_removed += 1
            continue
        existing_rows.append(row)
        if fingerprint:
            fingerprints.add(fingerprint)

    by_id = {
        str(row.get("ID partido", "")).strip(): row
        for row in existing_rows if str(row.get("ID partido", "")).strip()
    }
    added = 0
    for fixture in live_rows:
        if str(fixture.get("sport", "")).lower() != "football":
            continue
        if str(fixture.get("status", "")).upper() not in FINISHED_STATUSES:
            continue
        stamp = _history_datetime(fixture.get("kickoff_utc"))
        if stamp is None or stamp >= now_dt:
            continue
        home_score, away_score = fixture.get("home_score"), fixture.get("away_score")
        try:
            int(home_score); int(away_score)
        except (TypeError, ValueError):
            continue
        fingerprint = (
            stamp.isoformat(),
            _history_team_key(fixture.get("home_team")),
            _history_team_key(fixture.get("away_team")),
        )
        source_id = str(fixture.get("record_key") or "").strip()
        if (source_id and source_id in by_id) or fingerprint in fingerprints:
            continue
        if not fixture.get("home_team") or not fixture.get("away_team"):
            continue
        row = {
            "ID partido": source_id or str(fixture.get("source_match_id") or ""),
            "Fecha UTC": stamp.isoformat(),
            "Competición": fixture.get("competition", ""),
            "Código competición": fixture.get("competition_id", ""),
            "ID equipo local": fixture.get("home_team_id", ""),
            "Local": fixture.get("home_team", ""),
            "ID equipo visitante": fixture.get("away_team_id", ""),
            "Visitante": fixture.get("away_team", ""),
            "Estado": "FINISHED",
            "Goles local": str(int(home_score)),
            "Goles visitante": str(int(away_score)),
        }
        existing_rows.append(row)
        if row["ID partido"]:
            by_id[row["ID partido"]] = row
        fingerprints.add(fingerprint)
        added += 1

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(existing_rows)
    return output.getvalue(), added, duplicates_removed


def _row(source,sport,match_id,comp_id,comp,country,season,kickoff,home_id,home,away_id,away,
         status,home_score=None,away_score=None,home_ht=None,away_ht=None,venue=None,updated=None):
    if match_id is None or not home or not away or not kickoff:
        raise ValueError(f"Registro incompleto de {source}: falta ID, equipo o fecha")
    return {"record_key":f"{source}:{sport}:{match_id}","source":source,"source_match_id":str(match_id),
    "sport":sport,"competition_id":str(comp_id or ""),"competition":str(comp or ""),
    "country":str(country or ""),"season":str(season or ""),"kickoff_utc":str(kickoff),
    "home_team_id":str(home_id or ""),"home_team":str(home),"away_team_id":str(away_id or ""),
    "away_team":str(away),"status":str(status or "UNKNOWN"),
    "home_score":"" if home_score is None else str(home_score),
    "away_score":"" if away_score is None else str(away_score),
    "home_halftime_score":"" if home_ht is None else str(home_ht),
    "away_halftime_score":"" if away_ht is None else str(away_ht),
    "venue":str(venue or ""),"source_updated_at":str(updated or ""),"retrieved_at":utc_now().isoformat()}

def normalize_football_data(m):
    c=m.get("competition") or {}; a=m.get("area") or c.get("area") or {}
    s=m.get("season") or {}; h=m.get("homeTeam") or {}; v=m.get("awayTeam") or {}
    sc=m.get("score") or {}; ft=sc.get("fullTime") or {}; ht=sc.get("halfTime") or {}
    return _row("football-data","football",m.get("id"),c.get("id"),c.get("name"),a.get("name"),
        s.get("startDate"),m.get("utcDate"),h.get("id"),h.get("name"),v.get("id"),v.get("name"),
        m.get("status"),ft.get("home"),ft.get("away"),ht.get("home"),ht.get("away"),
        m.get("venue"),m.get("lastUpdated"))

def normalize_apisports_football(g):
    f=g.get("fixture") or {}; l=g.get("league") or {}; t=g.get("teams") or {}
    h=t.get("home") or {}; a=t.get("away") or {}; goals=g.get("goals") or {}
    ht=(g.get("score") or {}).get("halftime") or {}
    return _row("api-sports","football",f.get("id"),l.get("id"),l.get("name"),l.get("country"),
        l.get("season"),f.get("date"),h.get("id"),h.get("name"),a.get("id"),a.get("name"),
        (f.get("status") or {}).get("short"),goals.get("home"),goals.get("away"),
        ht.get("home"),ht.get("away"),(f.get("venue") or {}).get("name"),f.get("timestamp"))

def normalize_apisports_basketball(g):
    l=g.get("league") or {}; t=g.get("teams") or {}; h=t.get("home") or {}; a=t.get("away") or {}
    sc=g.get("scores") or {}; hs=sc.get("home") or {}; aws=sc.get("away") or {}
    return _row("api-sports","basketball",g.get("id"),l.get("id"),l.get("name"),l.get("country"),
        l.get("season"),g.get("date"),h.get("id"),h.get("name"),a.get("id"),a.get("name"),
        (g.get("status") or {}).get("short"),hs.get("total"),aws.get("total"),venue=g.get("arena"),
        updated=g.get("date"))

def fetch_football_data(start,end,token):
    rows=[]
    for lo,hi in chunks(start,end,10):
        r=requests.get("https://api.football-data.org/v4/matches",headers={"X-Auth-Token":token},
            params={"dateFrom":lo.isoformat(),"dateTo":hi.isoformat()},timeout=TIMEOUT)
        if r.status_code!=200: raise RuntimeError(f"Football-Data {lo}–{hi}: HTTP {r.status_code} {r.text[:200]}")
        data=r.json(); matches=data.get("matches")
        if not isinstance(matches,list): raise RuntimeError("Football-Data no devolvió una lista válida")
        count=(data.get("resultSet") or {}).get("count")
        if count is not None and int(count)!=len(matches): raise RuntimeError("Contador Football-Data inconsistente")
        rows.extend(normalize_football_data(x) for x in matches)
    return rows

def fetch_apisports(sport,start,end,token):
    base="https://v3.football.api-sports.io" if sport=="football" else "https://v1.basketball.api-sports.io"
    endpoint="fixtures" if sport=="football" else "games"
    normalize=normalize_apisports_football if sport=="football" else normalize_apisports_basketball
    rows=[]; day=start
    while day<=end:
        r=requests.get(f"{base}/{endpoint}",headers={"x-apisports-key":token},
            params={"date":day.isoformat(),"timezone":"America/Mexico_City"},timeout=TIMEOUT)
        if r.status_code!=200: raise RuntimeError(f"API-Sports {sport} {day}: HTTP {r.status_code}")
        data=r.json()
        if data.get("errors"): raise RuntimeError(f"API-Sports {sport} {day}: {data['errors']}")
        games=data.get("response")
        if not isinstance(games,list): raise RuntimeError(f"API-Sports {sport} {day}: respuesta inválida")
        rows.extend(normalize(x) for x in games); day+=timedelta(days=1)
    return rows

def configured_providers(environ=None, start=None, end=None):
    """Return only providers whose credentials and explicit switches are configured.

    Providers are independent: a missing token for one source must not prevent
    another configured source from running. Each normalizer keeps its own
    source namespace in record_key.
    """
    env = os.environ if environ is None else environ
    providers = []
    if start is None or end is None:
        today = utc_now().astimezone(MEXICO).date()
        default_start, default_end = date_window(today)
        start = default_start if start is None else start
        end = default_end if end is None else end
    football_data_token = (env.get("FOOTBALL_DATA_TOKEN") or "").strip()
    if football_data_token:
        providers.append(("football-data", lambda: fetch_football_data(
            start, end, football_data_token
        )))

    api_key = (env.get("API_SPORTS_KEY") or "").strip()
    api_enabled = (env.get("EDGE_SYNC_API_SPORTS", "false") or "").lower() == "true"
    if api_key and api_enabled:
        providers.extend([
            ("api-sports-football", lambda: fetch_apisports("football", start, end, api_key)),
            ("api-sports-basketball", lambda: fetch_apisports("basketball", start, end, api_key)),
        ])
    return providers


def merge_rows(existing,incoming):
    by_key={r["record_key"]:r.copy() for r in existing if r.get("record_key")}
    added=changed=0
    for row in incoming:
        key=row["record_key"]; old=by_key.get(key)
        if old is None: by_key[key]=row; added+=1
        else:
            # Una respuesta parcial no debe borrar datos válidos ya recibidos
            # del mismo proveedor; sí se aceptan cambios explícitos no vacíos.
            merged=old.copy()
            for field,value in row.items():
                if value not in (None,"") or not merged.get(field):
                    merged[field]=value
            if {k:v for k,v in old.items() if k!="retrieved_at"}!={k:v for k,v in merged.items() if k!="retrieved_at"}:
                by_key[key]=merged
                changed+=1
            else:
                merged["retrieved_at"]=row.get("retrieved_at",old.get("retrieved_at",""))
                by_key[key]=merged
    return list(by_key.values()),added,changed

def run_sync():
    if BRANCH!="edge-v2-development": raise RuntimeError("Bloqueo: rama destino no autorizada.")
    gh=os.getenv("EDGE_GITHUB_TOKEN")
    if not gh:
        raise RuntimeError("Falta EDGE_GITHUB_TOKEN para leer y publicar la sincronización.")
    today=utc_now().astimezone(MEXICO).date(); start,end=date_window(today)
    csv_data,csv_sha=github_read(LIVE_PATH,gh); state_data,state_sha=github_read(STATE_PATH,gh)
    history_data,_=github_read_main_history(gh)
    predictions_data,_=github_read(PREDICTIONS_PATH,gh)
    featured_data,_=github_read(FEATURED_PATH,gh)
    all_markets_data,_=github_read(ALL_MARKETS_PATH,gh)
    prospective_data,_=github_read(PROSPECTIVE_PATH,gh)
    existing=read_csv_rows(csv_data)
    state=json.loads(state_data) if state_data else {"schema_version":1,"sources":{}}
    providers=configured_providers(start=start, end=end)
    if not providers:
        raise RuntimeError(
            "No hay proveedores configurados. Define el token de al menos una fuente "
            "habilitada; EDGE_GITHUB_TOKEN por sí solo no consulta datos deportivos."
        )
    incoming=[]; results={}; failures=[]
    for name,fn in providers:
        try:
            data=fn(); incoming.extend(data); results[name]={"status":"ok","received":len(data)}
        except Exception as exc:
            failures.append(name); results[name]={"status":"error","message":str(exc)[:400]}
    if not incoming:
        raise RuntimeError("Ninguna fuente entregó datos; no se guardó nada. "+json.dumps(results,ensure_ascii=False))
    merged,added,changed=merge_rows(existing,incoming); now=utc_now().isoformat()
    state.update({"schema_version":1,"last_attempt":now,
        "last_window":{"from":start.isoformat(),"to":end.isoformat()},
        "last_successful_sync":now if not failures else state.get("last_successful_sync"),
        "sources":results,"records_total":len(merged),"records_received_this_run":len(incoming),
        "records_added":added,"records_updated":changed,"partial_failure":bool(failures)})
    files_to_publish = {
        LIVE_PATH: csv_text(merged),
        STATE_PATH: json.dumps(state,ensure_ascii=False,indent=2),
    }
    if history_data is not None:
        # El histórico canónico de main puede llevar retraso respecto al feed operativo.
        # Enriquecemos SOLO la entrada del motor con partidos recientes ya finalizados;
        # el CSV histórico canónico y su progreso permanecen intactos.
        prediction_history, recent_history_added, duplicate_history_rows_removed = merge_prediction_history(
            history_data, merged, now=utc_now()
        )
        state["prediction_history_recent_matches_added"] = recent_history_added
        state["prediction_history_duplicate_rows_removed"] = duplicate_history_rows_removed
        files_to_publish[STATE_PATH] = json.dumps(state, ensure_ascii=False, indent=2)
        prediction_ledger = build_prediction_ledger(
            merged, prediction_history, predictions_data or ""
        )
        files_to_publish[PREDICTIONS_PATH] = prediction_ledger
        all_markets_ledger = build_all_market_ledger(
            prediction_ledger, merged, all_markets_data or ""
        )
        files_to_publish[ALL_MARKETS_PATH] = all_markets_ledger
        featured_ledger = build_featured_recommendations(
            prediction_ledger, merged, featured_data or ""
        )
        files_to_publish[FEATURED_PATH] = featured_ledger
        prospective_ledger = build_prospective_ledger(
            prediction_ledger, prospective_data or ""
        )
        files_to_publish[PROSPECTIVE_PATH] = prospective_ledger
    commit_sha=github_write_many(
        files_to_publish,gh,
        "EDGE: sincronizar partidos, pronósticos y estado en un solo commit"
    )
    state["github_commit"]=commit_sha
    return state

if __name__=="__main__":
    try:
        result=run_sync(); print(json.dumps(result,ensure_ascii=False,indent=2))
        if result.get("partial_failure"): sys.exit(2)
    except Exception as exc:
        print(f"EDGE LIVE SYNC ERROR: {exc}",file=sys.stderr); sys.exit(1)
