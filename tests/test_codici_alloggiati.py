"""I codici delle schedine sono quelli del portale; le schedine salvate con i vecchi codici restano valide."""
from datetime import date

from adempimenti_lab import CODICI_LAB_COMUNI, CODICI_LAB_DOCUMENTI, CODICI_LAB_STATI, codice_attuale
from models import Alloggiato, db
import hotel as h
from test_hotel import OGGI, hotel_base, nuova  # noqa: F401


def test_repertorio():
    assert CODICI_LAB_STATI['Germania'] == '100000216' and CODICI_LAB_COMUNI['Roma'] == ('412058091', 'RM')
    assert set(CODICI_LAB_DOCUMENTI.values()) == {'IDENT', 'IDELE', 'PASOR'}
    assert all(len(c) == 9 and c.startswith('100000') for c in CODICI_LAB_STATI.values())
    assert codice_attuale('PASSL') == 'PASOR' and codice_attuale('100000100') == '100000100' and codice_attuale(None) is None


def test_vecchi_codici_letti_senza_cambiare_i_dati(hotel_base, client):
    p = nuova(hotel_base, OGGI, 2)
    p.alloggiati.append(Alloggiato(tipo='17', cognome='Weber', nome='Jonas', sesso='M', data_nascita=date(1980, 5, 1),
                                   stato_nascita='990000001', cittadinanza='990000001', tipo_documento='PASSL',
                                   numero_documento='X1', luogo_rilascio='990000001'))
    p.alloggiati.append(Alloggiato(tipo='19', cognome='Weber', nome='Lena', sesso='F', data_nascita=date(1982, 1, 2),
                                   stato_nascita='990000001', cittadinanza='100000216'))
    h.check_in(p)
    db.session.commit()
    righe = client.get(f'/alloggiati?data={OGGI.isoformat()}&formato=txt').data.decode().split('\r\n')
    assert len(righe) == 2 and all(len(r) == 168 for r in righe)
    assert '100000216100000216PASORX1' in righe[0] and '990000' not in ''.join(righe) and 'PASSL' not in ''.join(righe)
    pagina = client.get(f'/adempimenti/{p.id}/schedine').data.decode()
    assert 'value="100000216"' in pagina and 'value="990000001"' not in pagina and '412058091' in pagina
    assert p.alloggiati[0].stato_nascita == '990000001'
