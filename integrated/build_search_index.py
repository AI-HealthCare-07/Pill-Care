from collections import Counter
from pillcare.product_index import ensure,get_index
if __name__=='__main__':
    key,n=ensure(); rows=get_index()
    print('INDEX VERSION: 2.1.0')
    print('PRODUCTS:',n)
    print('FORM FOUND:',sum(bool(r['dosage_form']) for r in rows))
    print('STRENGTH FOUND:',sum(bool(r['strengths']) for r in rows))
    print('COMPLEX STRENGTH:',sum(r['complex_strength'] for r in rows))
    print('PARENTHETICAL CANDIDATE:',sum(bool(r['ingredient_candidate']) for r in rows))
    print('FINGERPRINT:',key)
