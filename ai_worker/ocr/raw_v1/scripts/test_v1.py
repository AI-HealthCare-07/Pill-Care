import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from main import extract,reconstruct,native_text

def field(text,x,y):
    return {'inferText':text,'boundingPoly':{'vertices':[{'x':x,'y':y},{'x':x+30,'y':y+10}]}}
_,tokens=next(extract({'images':[{'fields':[field('500mg',100,20),field('성분',0,20),field('【주의】',0,0)]}]}))
assert reconstruct(tokens)[0]=='【주의】\n성분 500mg'
assert native_text(tokens)=='500mg 성분 【주의】'
assert reconstruct([])[0]==''
print('Synthetic tests passed')
