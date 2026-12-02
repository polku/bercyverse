from bercyverse.veille import _FICHIER_EXCLU, correspond, document_principal, jetons, pdf_du_document

# Extrait réduit de la mise en page actuelle d'une publication de la Cour (rapport + réponses + communiqué).
PAGE = """
<a href="/fr/documents/57199" class="btn" title="(nouvelle fenêtre)" target="_blank" data-document="Rapport d'observations définitives">Lire le document</a>
<a href="/fr/documents/57204" target="_blank" data-document="Réponse du directeur général">Réponse du directeur général</a>
<a href="/fr/documents/57203" target="_blank" data-document="Communiqué">Lire le document</a>
"""


def test_document_principal_ignore_reponses_et_communique():
    assert document_principal(PAGE) == "/fr/documents/57199"


def test_document_principal_sans_rapport():
    page = '<a href="/fr/documents/1" data-document="Réponse de la ministre">x</a>'
    assert document_principal(page) is None


def test_document_principal_pdf_direct():
    page = ('<a href="/sites/default/files/2023-10/x-ENIM.pdf" title="Observations définitives" aria-hidden="true">'
            '<a href="/sites/default/files/2023-10/x-ENIM.pdf" class="btn" data-document="Observations définitives">'
            '<a href="/fr/documents/66110" data-document="Réponse de la présidente">')
    assert document_principal(page) == "/sites/default/files/2023-10/x-ENIM.pdf"


def test_document_principal_prefere_le_rapport_au_refere():
    page = ('<a href="/fr/documents/1" data-document="Référé">'
            '<a href="/fr/documents/2" data-document="Observations définitives">')
    assert document_principal(page) == "/fr/documents/2"


def test_document_principal_ecarte_les_arrets():
    assert document_principal('<a href="/fr/documents/62607" data-document="Arrêt">x</a>') is None


def test_fichiers_exclus():
    for f in ["20230907-S2023-0829-Odeadom-rep-Pdt-CA-Odeadom", "S-2022-2019-Ano", "S-2022-1964_Ano",
              "20250701-arret-S2025-0944-Ecpad"]:
        assert _FICHIER_EXCLU.search(f), f
    for f in ["20230504-S2023-0412-CNES", "20250219-S2025-0001-Entretien-des-voies-navigables-exemple-de-VNF",
              "20231006-S2023-0641-Cereq", "20240418-S2023-1361_ANTS"]:
        assert not _FICHIER_EXCLU.search(f), f


def test_pdf_du_document():
    h = '<div data-src="/sites/default/files/pdf/1/fonts/a.woff"></div><iframe src="/sites/default/files/2021-10/20211007-S2021-1592-1-Business-France.pdf">'
    assert pdf_du_document(h) == "/sites/default/files/2021-10/20211007-S2021-1592-1-Business-France.pdf"


def _org(nom: str, sigle: str | None = None):
    return (nom, frozenset(jetons(nom)), sigle)


ORGS = {
    "ecm": _org("École centrale de Marseille"),
    "anr": _org("Agence nationale de la recherche", "anr"),
    "vnf": _org("Voies navigables de France", "vnf"),
    "genes": _org("Groupe des écoles nationales d'économie et statistique", "genes"),
    "ans": _org("Agence nationale du sport", "ans"),
}


def test_correspond_nom_complet():
    assert correspond("ecole-centrale-de-marseille", ORGS) == "ecm"
    assert correspond("ecole-centrale-de-marseille-exercices-2018-2022", ORGS) == "ecm"
    assert correspond("lenseignement-superieur-face-au-defi", ORGS) is None


def test_correspond_sigle_avec_mots_du_nom():
    assert correspond("lagence-nationale-de-la-recherche-anr-une-trajectoire-budgetaire-devenue-insoutenable", ORGS) == "anr"
    assert correspond("lentretien-des-voies-navigables-lexemple-de-vnf", ORGS) == "vnf"


def test_correspond_ecarte_les_homonymes_de_sigle():
    assert correspond("commune-de-saint-genes-du-retz-puy-de-dome-2", ORGS) is None
    assert correspond("la-prevention-de-lobesite-chez-les-jeunes-15-25-ans", ORGS) is None


def test_date_depot_senat():
    from datetime import date

    from bercyverse.veille import date_depot_senat

    h = "<p>Rapport g&eacute;n&eacute;ral n&deg;&nbsp;139 (2025-2026), tome III, annexe 15, d&eacute;pos&eacute; le  24 novembre 2025</p>"
    assert date_depot_senat(h) == date(2025, 11, 24)
    assert date_depot_senat("<p>déposé le 1er décembre 2025</p>") == date(2025, 12, 1)
    assert date_depot_senat("<p>aucune date</p>") is None
