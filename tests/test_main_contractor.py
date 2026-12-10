from oahu_solar import main_contractor as M


def test_brand_main_contractor_hidden_by_electrician(tmp_path, monkeypatch):
    raw = tmp_path / "raw.csv"
    raw.write_text(
        "objectid,contractor,contractorelectrical\n"
        '1,"VIVINT SOLAR INC  \n94-155 Leoole St / State Lic: CT1",NORMAN R STITES\n'  # hidden: kept
        "2,SUNRUN INSTALLATION SVS INC,SUNRUN INSTALLATION SVS INC\n"                 # already found: skipped
        "3,SUNRUN INSTALLATION SVS INC,NONE\n"                                         # already found: skipped
        "4,ACME SOLAR,PAUMALU ELECTRIC INC\n")                                         # not a brand: skipped
    monkeypatch.setattr(M, "FILE", tmp_path / "out.csv")
    assert M.build(raw) == 1
    assert M.load() == {"1": "VIVINT SOLAR INC"}
