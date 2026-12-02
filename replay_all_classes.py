"""Artificial 12-train experiment, both directions, all six classes."""
from replay import req,write
from fleet_profiles import profile
import fleet_simulator as s

def main():
    rows=[]
    rs=[req(f'{k}_{d}',k,d,entry=i*260+(100 if d=='UP' else 0)) for d in ('DN','UP') for i,k in enumerate(('GJ','GJX','ITX','KTX','BD','FRT'))]
    for name in ('reference','transfer_mild','transfer_shared','transfer_freight'):
        cfg=profile(name)
        solo={q.train.id:s.run([q],cfg,record=False).states[0].completion for q in rs}
        r=s.run(rs,cfg,record=False);ds=[x.completion-solo[x.req.train.id] for x in r.states if x.done]
        rows.append(dict(scenario=name,status=r.status,completed=len(ds),n=len(rs),violations=len(r.violations),total_delay=sum(ds),max_delay=max(ds,default=0)))
    write('fleet_all_classes_synthetic.csv',rows)
if __name__=='__main__':main()
