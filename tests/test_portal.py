from oahu_solar import portal as P


def rec(desc, created="2026-03-02T00:00:00.000Z", status="Issued"):
    return {"Name": "BP-2026-1", "Id": "x", "MUSW__Description__c": desc, "Applicant__c": "SUNRUN INC",
            "RecordType": {"Name": "Building Permit"}, "MUSW__Status__c": status, "MUSW__Phase__c": "Inspection",
            "CreatedDate": created, "MUSW__Issue_Date__c": None}


def test_parse_tmk_and_house():
    p = P.parse(rec("[TMK: 91026053][EFR] 91-0174 OLAI ST // Install (1) Tesla Powerwall 3 battery"))
    assert p["tmks"] == ["91026053"] and p["house"] == "91-174" and p["address"] == "91-0174 OLAI ST"
    assert P.keep(p)
    q = P.parse(rec("(Site Dev Permit) [Properties:  91010121] (10/21)  // Golf club, battery storage"))
    assert q["tmks"] == ["91010121"] and q["house"] == ""
    r = P.parse(rec("(BP #862857)  [TMK: 91028039] 91-619-C POHAKUPUNA RD (rear dwelling) -- PV WITH BATTERY"))
    assert r["house"] == "91-619C" and P._house("91-619-C") == P._house("91-619C")


def test_keep_filters():
    assert not P.keep(P.parse(rec("[TMK: 12345678] 5 A ST // new roof")))                       # no battery
    assert not P.keep(P.parse(rec("[TMK: 12345678] 5 A ST // battery", status="Withdrawn")))


def test_match_needs_tmk_and_house():
    idx = P.index({"permits": [P.parse(rec("[TMK: 91026053] 91-0174 OLAI ST // ESS battery"))]})
    assert P.match(idx, "91026053", "91-174")
    assert not P.match(idx, "91026053", "91-176")   # another house on the same lot
    assert not P.match(idx, "91026054", "91-174")   # same number, different lot
    assert not P.match(idx, "", "91-174")


def test_lot_only_permit_needs_single_home():
    idx = P.index({"permits": [P.parse(rec("[TMK: 91027018]  TADEVICH RESIDENCE - ADD (1) BATTERY STORAGE"))]})
    assert P.match(idx, "91027018", "91-100", only_home_on_lot=True)
    assert not P.match(idx, "91027018", "91-100")
