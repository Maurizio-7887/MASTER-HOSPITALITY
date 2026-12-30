"""Esempi di tracciato e calcoli fiscali esclusivamente didattici.
Nessun invio, nessuna validazione XSD/SDI né identificativo reale.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from xml.etree.ElementTree import Element, SubElement, Comment, tostring

AVVISO='SIMULAZIONE – NESSUN VALORE FISCALE'
CENT=Decimal('0.01')

def denaro(v, *, positivo=False):
    try:
        n=Decimal(str(v).replace(',','.'))
        if not n.is_finite() or abs(n)>Decimal('10000000') or (positivo and n<=0) or n!=n.quantize(CENT):
            raise ValueError('Importo non valido: massimo due decimali.')
        return n.quantize(CENT)
    except (InvalidOperation,TypeError):
        raise ValueError('Importo non valido.')

def _doc(imponibile,aliquota,tipo,formato,split=False):
    base=denaro(imponibile,positivo=True); ali=denaro(aliquota,positivo=True)
    if ali>100:raise ValueError('Aliquota non valida.')
    iva=(base*ali/100).quantize(CENT,rounding=ROUND_HALF_UP)
    return dict(tipo=tipo,formato=formato,imponibile=str(base),aliquota=str(ali),iva=str(iva),
                totale=str(base+iva),pagamento_fornitore=str(base),iva_erario=str(iva),
                esigibilita='S' if split else None,avviso=AVVISO)

def split_payment(imponibile,aliquota):
    return {**_doc(imponibile,aliquota,'TD01','FPA12',True),
            'cedente':'Albergo Demo LAB IT','cedente_paese':'IT','cedente_id':'LAB-HOTEL',
            'cliente':'Comune Esempio LAB','cliente_paese':'IT','cliente_id':'LAB-PA',
            'destinatario':'LABPA0','descrizione':'Servizio alberghiero per ente pubblico - ipotesi split payment',
            'riferimento':'LAB-ORDINE-PA-01','regime':'split_payment'}

def td17(imponibile,aliquota):
    # IVA assolta dal committente: non è un versamento al portale; nessuna inferenza sulla detraibilità.
    d=_doc(imponibile,aliquota,'TD17','FPR12')
    d.pop('iva_erario')  # IVA da assolvere non significa versamento diretto di questo importo.
    return {**d,
            'cedente':'Portale estero LAB B','cedente_paese':'IE','cedente_id':'LAB-PORTALE-IE',
            'cliente':'Albergo Demo LAB IT','cliente_paese':'IT','cliente_id':'LAB-HOTEL',
            'destinatario':'LAB0000','descrizione':'Servizi di intermediazione OTA da prestatore UE - integrazione',
            'riferimento':'LAB-OTA-B10','regime':'reverse_charge','iva_da_assolvere':d['iva']}

def xml_lab(d,numero,giorno):
    """Esempio leggibile del tracciato; NON è un file FatturaPA conforme né trasmissibile."""
    root=Element('FatturaElettronica',versione=d['formato'])
    root.append(Comment(AVVISO+' - struttura didattica incompleta, non valida per SdI'))
    def el(parent,k,v=None):
        x=SubElement(parent,k)
        if v is not None:x.text=str(v)
        return x
    head=el(root,'FatturaElettronicaHeader')
    tr=el(head,'DatiTrasmissione');el(tr,'FormatoTrasmissione',d['formato']);el(tr,'CodiceDestinatario',d['destinatario'])
    for prefix,nome in [('cedente','CedentePrestatore'),('cliente','CessionarioCommittente')]:
        an=el(el(head,nome),'DatiAnagrafici');idiva=el(an,'IdFiscaleIVA')
        el(idiva,'IdPaese',d[prefix+'_paese']);el(idiva,'IdCodice',d[prefix+'_id'])
        el(el(an,'Anagrafica'),'Denominazione',d[prefix])
    body=el(root,'FatturaElettronicaBody');gen=el(el(body,'DatiGenerali'),'DatiGeneraliDocumento')
    for k,v in [('TipoDocumento',d['tipo']),('Divisa','EUR'),('Data',giorno),('Numero',numero),
                ('ImportoTotaleDocumento',d['totale']),('Causale',AVVISO),('Causale',d['riferimento'])]:el(gen,k,v)
    servizi=el(body,'DatiBeniServizi')
    for i,gruppo in enumerate(d.get('gruppi') or [d],1):
        riga=el(servizi,'DettaglioLinee')
        for k,v in [('NumeroLinea',i),('Descrizione',d['descrizione']),('Quantita','1.00'),
                    ('PrezzoUnitario',gruppo['imponibile']),('PrezzoTotale',gruppo['imponibile']),('AliquotaIVA',gruppo['aliquota'])]:el(riga,k,v)
        rie=el(servizi,'DatiRiepilogo')
        for k,v in [('AliquotaIVA',gruppo['aliquota']),('ImponibileImporto',gruppo['imponibile']),('Imposta',gruppo['iva'])]:el(rie,k,v)
        if d.get('esigibilita'):el(rie,'EsigibilitaIVA',d['esigibilita'])
    if d['tipo']=='TD01':
        pag=el(body,'DatiPagamento');el(pag,'CondizioniPagamento','TP02')
        det=el(pag,'DettaglioPagamento');el(det,'ImportoPagamento',d['pagamento_fornitore'])
    return tostring(root,encoding='utf-8',xml_declaration=True)

def fattura(privato,riferimento,snapshot):
    """Mappatura dell'immagine contabile esistente al solo esempio XML FPR12.
    L'imposta di soggiorno resta esplicitamente fuori dal totale dei servizi.
    """
    gruppi=[{k:str(denaro(g[k])) for k in ('imponibile','iva','aliquota')} for g in snapshot['iva']]
    base=sum((denaro(g['imponibile']) for g in gruppi),Decimal(0))
    iva=sum((denaro(g['iva']) for g in gruppi),Decimal(0))
    return dict(tipo='TD01',formato='FPR12',cedente='Albergo Demo LAB IT',cedente_paese='IT',cedente_id='LAB-HOTEL',
                cliente=privato['nome'],cliente_paese=privato['paese'],cliente_id=privato['identificativo'],
                destinatario='LAB0000',descrizione='Servizi soggiorno (imposta di soggiorno fuori da questo estratto)',
                riferimento=riferimento,imponibile=str(base),iva=str(iva),totale=str(base+iva),
                pagamento_fornitore=str(base+iva),gruppi=gruppi,avviso=AVVISO)

def nota_credito(privato,riferimento,det,nota):
    base=fattura(privato,riferimento,{'iva':[dict(imponibile=det.imponibile,iva=det.iva,aliquota=det.aliquota)]})
    return {**base,'tipo':'TD04','descrizione':'Nota di credito LAB - '+nota.motivo}
