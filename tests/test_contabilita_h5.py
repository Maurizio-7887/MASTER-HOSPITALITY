from decimal import Decimal
import pytest
from contabilita_h5 import riconcilia

@pytest.mark.parametrize("incasso,residuo",[(340,0),(200,140),(0,340)])
def test_riconcilia(incasso,residuo):
    r=riconcilia(400,60,incasso)
    assert r["netto"]==Decimal("340")
    assert r["residuo"]==Decimal(str(residuo))
    assert r["dare"]==r["avere"]==Decimal(str(460+incasso))
    assert r["quadrato"]

@pytest.mark.parametrize("args",[(400,401,0),(400,60,341),(400,60,-1)])
def test_rifiuta(args):
    with pytest.raises(ValueError):
        riconcilia(*args)
