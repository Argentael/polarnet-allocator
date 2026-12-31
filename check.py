from policy import choose
pool=('A','B')
for cap in (1,50,100):
    counts={}
    for i in range(2*cap):
        q=choose(pool,counts,None,False,cap)
        assert q==('A' if i<cap else 'B')
        counts[q]=counts.get(q,0)+1
    try: choose(pool,counts,None,False,cap)
    except RuntimeError: pass
    else: raise AssertionError
    assert choose(pool,counts,'B',True,cap)=='B'
    counts['A']-=1
    assert choose(pool,counts,None,False,cap)=='A'
    assert choose(pool,counts,'B',False,cap)=='A'
    counts['B']-=1
    assert choose(pool,counts,'B',False,cap)=='B'
print('Policy tests OK')
