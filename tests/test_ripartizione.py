import pytest
from ripartizione import ripartisci, dividi_importi

@pytest.mark.parametrize('totale,quote,atteso', [(10000,[1,1,1],[3334,3333,3333]),(51500,[40250,11250],[40250,11250]),(1,[1,1,1],[1,0,0]),(0,[1,2],[0,0]),(101,['0.25','0.75'],[25,76])])
def test_quote(totale,quote,atteso):
    assert ripartisci(totale,quote)==atteso

@pytest.mark.parametrize('totale,quote', [(-1,[1]),(1,[]),(1,[0]),(1,[-1,2]),(1,['NaN']),(1.2,[1])])
def test_errori(totale,quote):
    with pytest.raises(ValueError): ripartisci(totale,quote)

def test_quadratura():
    for totale in range(1000):
        assert sum(ripartisci(totale,[1,3,7]))==totale

def test_manuale():
    assert dividi_importi(51500,[40250,11250])==[40250,11250]
    with pytest.raises(ValueError): dividi_importi(51500,[40250,11249])
