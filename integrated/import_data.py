import argparse
from pillcare.db import import_csv,import_excel,count,init
p=argparse.ArgumentParser();p.add_argument('--mfds',nargs='+',default=[]);p.add_argument('--edrug');a=p.parse_args();init()
for f in a.mfds: print('완료',import_csv(f))
if a.edrug: print('완료',import_excel(a.edrug))
print('고유 제품:',count())
