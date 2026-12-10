from oahu_solar import arcadia as A

REPORT = """PERMIT LISTING REPORT (11/01/2025 TO 11/30/2025)
Solar- Residential
11/17/2025 SOLR-25-2193 280 W ORANGE GROVE
AVE
Arcadia, CA 91006-1817
SOLAR TECH ENERGY
SYSTEMS INC*
EL CAJON
INSTALL RESIDENTIAL ROOF
MOUNTED SOLAR PV SYSTEM & ESS
$591.80 $0.00
APN # 5770015023
04/10/2019 SOLR-19-0689 1209 S FOURTH AVE
Arcadia, CA
CHUNJU Chang
1209 4th. AVE
CHUNJU Chang ROOF MOUNTED SOLAR SYSTEM
15 MODULES 15 OPTIMIZERS
$308.24 $0.00
APN # 5781020050
Totals for Solar- ResidentialRecord(s) 2 $900.04 $0.00
Reroof- Residential
11/21/2025 ROOF-25-2413 2233 CANYON RD
Arcadia, CA 91006-1509
SEMPER SOLARIS
CONSTRUCTION INC*
T.O; RE-ROOF UNDER SOLAR
ARRAY ONLY
$330.90 $7,800.00
APN # 5765033010
Totals for Reroof- ResidentialRecord(s) 1 $330.90 $7,800.00
"""


def test_parse_report_and_classify():
    a, b, c = A.parse_report(REPORT)
    assert (a["address"], a["apn"], a["section"]) == ("280 W ORANGE GROVE AVE", "5770015023", "Solar- Residential")
    assert A.kind(a) == "solar+battery" and A.installer(a) == "Solar Tech Energy"
    assert A.kind(b) == "solar" and A.installer(b) == ""          # owner-builder: no company, no name kept
    assert A.description(b).startswith("ROOF MOUNTED SOLAR SYSTEM")  # the owner's name is left out
    assert A.kind(c) == "solar_seen"                                 # a re-roof under existing panels


def test_geometry_helpers():
    sq = [[0, 0], [2, 0], [2, 2], [0, 2]]
    assert A._area(sq) == 4 and A._centroid(sq) == (1, 1)
    assert A._inside(1, 1, sq) and not A._inside(3, 1, sq)


def test_owner_from_permit_lines():
    rec = {"lines": ["JING JIANG", "763 CARRIAGE HOUSE DR", "SOLARMAX", "RENEWABLE ENERGY", "PROVIDER INC*",
                     "Riverside", "Installation of a new ESS system"]}
    assert A.owner(rec) == "JING JIANG"
    # contractor first, no owner listed
    assert A.owner({"lines": ["TLP ELECTRIC", "INTEGRATIONS INC", "DBA: INFINITY SOLAR*", "ORANGE",
                              "Swap 1 existing 200A main electrical"]}) is None
