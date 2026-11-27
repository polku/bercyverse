from bercyverse.credits_programmes import decode


def test_variation_confirmee():
    # P150 (PAP Recherche, p.28) : AE, variation +1,71 %, fonds de concours, CP, variation +1,02 %
    t = [15365475722, 15628183638, 1.71, 25220000, 20490000, 15428142722, 15585143424, 1.02, 44297083, 39298600]
    assert decode(t) == ((15365475722, 15628183638), (15428142722, 15585143424), "variation")


def test_variation_incoherente_refusee():
    t = [100, 200, 1.71, 100, 200, 1.02]
    assert decode(t) is None


def test_egalite_et_cas_ambigus():
    assert decode([5, 5, 7, 7]) == ((5, 5), (7, 7), "egalite")
    assert decode([37460000, 37460000]) is None  # une seule paire : AE ou CP ? on ne devine pas
    assert decode([145000000, 100000000, -31.03]) is None
