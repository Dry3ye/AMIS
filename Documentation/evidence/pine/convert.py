"""Convert copied AMIS diagnostic lines from one chart and configuration."""
import argparse, csv, math
from datetime import datetime
from pathlib import Path

def convert(source, dest):
    tables = {
        'SIG': ('signals.csv','timestamp,model,side,entry_reference,stop_price,target_price,ind_atr,ind_er,ind_fast,ind_slow,ind_holdout'),
        'BAR': ('bars.csv','timestamp,open,high,low,close')}
    data = {k:{} for k in tables}
    for i, line in enumerate(source.read_text(encoding='utf-8-sig').splitlines(),1):
        for k, (_, header) in tables.items():
            _, marker, rest = line.partition('AMIS_'+k+',')
            if not marker:
                continue
            row = rest.strip().split(',')
            if len(row)!=len(header.split(',')):
                raise ValueError(f'Incomplete row at {i}')
            stamp=row[0]
            datetime.strptime(stamp,'%Y-%m-%dT%H:%M:%SZ')
            if stamp in data[k]:
                raise ValueError(f'Duplicate {k} time {stamp}. Use one trace only.')
            if k=='SIG' and (row[1] not in ('opening_break','trend_pullback','sweep_reclaim') or row[2] not in ('long','short') or row[-1] not in ('0','1')):
                raise ValueError(f'Bad signal at {i}')
            if not all(math.isfinite(float(v)) for v in row[3 if k=='SIG' else 1:]):
                raise ValueError(f'Nonfinite value at {i}')
            data[k][stamp]=row
    if not data['SIG']:
        raise ValueError('No signal evidence found')
    if data['BAR'] and data['SIG'].keys()-data['BAR'].keys():
        raise ValueError('Missing bars at signal times')
    dest.mkdir(parents=True,exist_ok=False)
    for k,(name,header) in tables.items():
        if data[k]:
            with (dest/name).open('w',newline='') as f:
                writer=csv.writer(f)
                writer.writerow(header.split(','))
                writer.writerows(data[k][t] for t in sorted(data[k]))
            print(name,len(data[k]))
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('dest',type=Path)
    args=parser.parse_args()
    convert(args.source,args.dest)
