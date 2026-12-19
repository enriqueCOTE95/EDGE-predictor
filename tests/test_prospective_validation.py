import csv, io, json, unittest
from prospective_validation import build_prospective_ledger, _read

def _csv(rows):
    out=io.StringIO()
    fields=list(rows[0])
    writer=csv.DictWriter(out,fieldnames=fields)
    writer.writeheader(); writer.writerows(rows)
    return out.getvalue()

def _base(status="PENDING"):
    return {
        "record_key":"football-data:football:123|2026-12-20T18:00:00+00:00",
        "fixture_record_key":"football-data:football:123",
        "source_match_id":"123","competition":"Test League",
        "kickoff_utc":"2026-12-20T18:00:00+00:00",
        "home_team":"Home","away_team":"Away",
        "generated_at_utc":"2026-12-17T10:00:00+00:00",
        "home_lambda":"1.55","away_lambda":"1.10",
        "snapshot_status":status,"actual_home_score":"2" if status=="EVALUATED" else "",
        "actual_away_score":"1" if status=="EVALUATED" else "",
        "evaluated_at_utc":"2026-12-20T20:00:00+00:00" if status=="EVALUATED" else "",
    }

class ProspectiveValidationTests(unittest.TestCase):
    def test_creates_three_coherent_prospective_variants(self):
        ledger=build_prospective_ledger(_csv([_base()]), now=__import__("datetime").datetime.fromisoformat("2026-12-17T12:00:00+00:00"))
        rows=_read(ledger)
        assert len(rows)==3
        assert {r["model_id"] for r in rows}=={"poisson_raw","two_band","multiobjective"}
        for row in rows:
            p=json.loads(row["probabilities_json"])
            assert abs(sum(p["1x2"])-1)<1e-10
            assert abs(p["double_chance"]["1X"]-(p["1x2"][0]+p["1x2"][1]))<1e-10
            assert abs(p["double_chance"]["X2"]-(p["1x2"][1]+p["1x2"][2]))<1e-10
            assert abs(p["over_2_5"]+p["under_2_5"]-1)<1e-10
            expected_lines = [
                "0.5", "1.0", "1.5", "2.0", "2.5", "3.0", "3.5",
                "4.0", "4.5", "5.0", "5.5", "6.0", "6.5", "7.0", "7.5",
            ]
            assert list(p["total_goals"]) == expected_lines
            assert p["total_goals"]["2.0"]["push"] > 0
            assert p["total_goals"]["2.5"]["push"] == 0
            assert p["team_goals"]["home"]["2.0"]["push"] > 0
            assert row["snapshot_status"]=="PENDING"

    def test_snapshot_probabilities_are_immutable_when_result_arrives(self):
        first=build_prospective_ledger(_csv([_base()]))
        before={r["record_key"]:r["probabilities_json"] for r in _read(first)}
        second=build_prospective_ledger(_csv([_base("EVALUATED")]),first)
        after=_read(second)
        assert len(after)==3
        assert all(r["snapshot_status"]=="EVALUATED" for r in after)
        assert {r["record_key"]:r["probabilities_json"] for r in after}==before
        assert all(r["actual_home_score"]=="2" and r["actual_away_score"]=="1" for r in after)

    def test_does_not_create_snapshot_after_kickoff(self):
        row=_base()
        row["generated_at_utc"]="2026-12-20T18:00:00+00:00"
        assert _read(build_prospective_ledger(_csv([row])))==[]
