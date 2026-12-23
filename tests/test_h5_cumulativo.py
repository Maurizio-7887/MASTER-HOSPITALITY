from decimal import Decimal
import pytest
from partitario_h5 import verifica_cumulativo

@pytest.mark.parametrize("totale,quote",[(300,[100,200]),("0.03",["0.01","0.02"]),(100,[25,25,50])])
def test_cumulativo_quadra(totale,quote):
    assert verifica_cumulativo(totale,quote)==Decimal(str(totale))

@pytest.mark.parametrize("totale,quote",[(300,[100,199]),(300,[300]),(300,[0,300]),(300,[-1,301]),(300,[])])
def test_cumulativo_non_valido(totale,quote):
    with pytest.raises(ValueError):
        verifica_cumulativo(totale,quote)
