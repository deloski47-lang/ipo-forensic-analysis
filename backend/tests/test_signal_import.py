from fastapi.testclient import TestClient
from app.main import app


def test_import(local_data_dir):
    with TestClient(app) as client:
        def new_case(name):
            return "/api/v1/cases/" + client.post("/api/v1/cases", json={"enteredName": name}).json()["caseId"]
        case = new_case("Example IPO")
        evidence = client.post(case + "/evidence", json={"evidenceKind": "manual_note", "title": "Source"}).json()
        header = client.get("/api/v1/observations/template.csv").text
        suffix = ",2025-01-01T14:00:00+05:30,,2025-01-01T09:00:00Z,Example\n"

        def upload(rows, path=case):
            return client.post(path + "/observations/import", params={"evidence_id": evidence["evidenceId"]},
                               files={"file": ("sample.csv", header + rows, "text/csv")})

        first = "GMP,-5" + suffix
        assert upload(first, new_case("Other IPO")).status_code == 422
        for bad in ["QIB,-1", "GMP,NaN", "NII,", "RETAIL,2%", "OTHER,0", "GMP,-5"]:
            assert upload(first + bad + suffix).status_code == 422
        assert upload(first.replace("+05:30", "")).status_code == 422
        assert upload(first.replace("09:00", "08:00")).status_code == 422
        assert client.get(case + "/observations").json()["total"] == 0
        rows = first + "QIB,0" + suffix + "NII,4.25" + suffix + "RETAIL,2" + suffix
        result = upload(rows)
        assert result.status_code == 201, result.text
        items = result.json()["items"]
        assert [r["indicatorCode"] for r in items] == ["GMP-01", "DEM-01", "DEM-02", "DEM-03"]
        assert all(r["reviewStatus"] == "candidate" and r["entryMethod"] == "imported" for r in items)
        assert items[0]["observedAt"] == "2025-01-01T08:30:00Z"
        assert items[0]["currency"] == "INR" and items[1]["valueNumeric"] == "0"
        assert upload("NII,12" + suffix + first.replace("-5", "-5.00")).status_code == 409
        assert client.get(case + "/observations").json()["total"] == 4
