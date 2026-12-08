import unittest
from datetime import date
from live_sync import chunks,date_window,merge_rows,normalize_football_data,read_csv_rows,csv_text

class LiveSyncTests(unittest.TestCase):
    def test_date_window(self):
        self.assertEqual(date_window(date(2026,12,7)),(date(2026,12,4),date(2026,12,17)))
    def test_chunks(self):
        self.assertEqual(list(chunks(date(2026,12,1),date(2026,12,17))),
            [(date(2026,12,1),date(2026,12,10)),(date(2026,12,11),date(2026,12,17))])
    def test_normalization(self):
        row=normalize_football_data({"id":7,"utcDate":"2026-12-08T19:00:00Z","status":"SCHEDULED",
            "competition":{"id":1,"name":"League"},"homeTeam":{"id":10,"name":"Home"},
            "awayTeam":{"id":20,"name":"Away"},"score":{"fullTime":{},"halfTime":{}}})
        self.assertEqual(row["record_key"],"football-data:football:7")
        self.assertEqual(row["home_score"],"")
    def test_merge_updates_fixture_and_preserves_other_source(self):
        old={"record_key":"football-data:football:7","status":"SCHEDULED","home_score":"","retrieved_at":"old"}
        other={"record_key":"api-sports:football:9","status":"NS","retrieved_at":"old"}
        new=dict(old,status="FINISHED",home_score="2",retrieved_at="new")
        rows,added,changed=merge_rows([old,other],[new]); by={x["record_key"]:x for x in rows}
        self.assertEqual((added,changed),(0,1)); self.assertEqual(by[old["record_key"]]["home_score"],"2")
        self.assertEqual(by[other["record_key"]]["status"],"NS")
    def test_csv_round_trip(self):
        self.assertEqual(read_csv_rows(csv_text([{"record_key":"k","sport":"football"}]))[0]["record_key"],"k")

if __name__=="__main__": unittest.main()
