from bercyverse import db
from bercyverse.relations import funder


def test_every_flow_has_a_financing_programme_and_an_organisme():
    c = db.connect()
    db.apply_schema(c)
    n_flux = c.execute("select count(*) from flux_financiers").fetchone()[0]
    if n_flux == 0:
        return  # base non construite : rien à vérifier ici
    orphans = c.execute("""select count(*) from flux_financiers f
        left join programmes p on p.code = f.programme_code
        left join organismes o on o.id = f.organisme_id
        where p.code is null or o.id is null""").fetchone()[0]
    assert orphans == 0


def test_no_double_counting_of_a_transfer():
    c = db.connect()
    dup = c.execute("""select count(*) from (select 1 from flux_financiers
        group by programme_code, organisme_id, nature having count(*) > 1) x""").fetchone()[0]
    assert dup == 0


def test_no_category_and_member_financed_by_the_same_programme():
    c = db.connect()
    n = c.execute("""select count(*) from flux_financiers a
        join organismes ca on ca.id = a.organisme_id and ca.kind = 'categorie'
        join flux_financiers b on b.programme_code = a.programme_code
        join organismes m on m.id = b.organisme_id and m.parent_id = ca.id""").fetchone()[0]
    assert n == 0


def test_funder_is_last_section_start_before_the_page():
    c = db.connect()
    row = c.execute("select document_id, code, start_page from programmes order by code limit 1").fetchone()
    if row:
        assert funder(c, row[0], row[2]) == row[1]
