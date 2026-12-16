"""Run from backend with the project interpreter and PYTHONPATH=. No database writes."""
from datetime import date, timedelta
from decimal import Decimal as D
from math import degrees
from time import perf_counter
from types import SimpleNamespace as Row
from app.domain.operations import metrics as m, durations as t, trajectory as g, requirements as r
from app.services.operations.reports import _validate_blocks
from fastapi import HTTPException
a,z=t.resolve_period(date(2026,1,2),6)
def test(label,got,want):
    print(label,got,'expected',want)
    assert got==want
test('06 Lagos -> 05 UTC',a.hour,5)
test('midnight crossing',t.duration_minutes(a+timedelta(hours=17),a+timedelta(hours=19)),120)
for i in [1438,1439,1440]:
    test('printed candidate '+str(i),t.closes_printed_day(i),i==1439)
test('DMR without log',m.period_balance('DMR',1440,0),0)
test('DDR short',m.period_balance('DDR',1440,1380),60)
test('lead',m.lag_days(D('3'),D('4.5')),D('1.5'))
test('lag',m.lag_days(D(5),D(3)),D(-2))
test('unknown',m.lag_days(None,D(4)),None)
pairs=[Row(footage_m=D(f),rotating_hours=D(h)) for f,h in [(120,2),(80,6),(99,0)]]
report=Row(progress_m=None,depth_end_m=None,depth_start_m=None,rotating_hours=None,scope='drilling')
test('matched ROP',m.compute_rop(*m.penetration(report,pairs)),D(25))
test('zero denominator',m.compute_rop(D(120),D(0)),None)
test('completion',m.compute_rop(D(120),D(2),scope='completion'),None)
test('dogleg degree',round(degrees(g.dogleg_angle(0,0,3,0)),6),3)
test('azimuth wrap',round(degrees(g.dogleg_angle(90,359,90,1)),6),2)
for k in ('NPT','UPA','Planned'):
    test(k,'cause_code' in r.mandatory_fields(k),k!='Planned')
for n in (24,1440,14400):
    rows=[dict(sequence_no=i+1,started_at=a+timedelta(minutes=i),ended_at=a+timedelta(minutes=i+1)) for i in range(n)]
    start=perf_counter()
    _validate_blocks(rows[::-1],a,a+timedelta(minutes=n))
    print('adjacent reversed',n,round((perf_counter()-start)*1000,3),'ms')
for start,end,code in [(0,2,409),(1,1,422),(-1,1,422)]:
    try:_validate_blocks([rows[0],dict(sequence_no=2,started_at=a+timedelta(minutes=start),ended_at=a+timedelta(minutes=end))],a,z)
    except HTTPException as e:test('interval refusal',e.status_code,code)
    else:raise AssertionError(code)
from app.services.operations.analytics import report_hours
from app.services.operations.elapsed import _bucket
from app.schemas.operations import OpsActivityBlockIn
from app.domain.operations.schedule import elapsed_from
b=OpsActivityBlockIn(sequence_no=1,started_at=a,ended_at=a+timedelta(hours=1),duration_minutes=60,classification='Planned',allocation='NPT',is_productive=False)
test('Planned/NPT analytics NPT hours',report_hours([b],'DDR',60)['npt_hours'],0)
test('Planned/NPT elapsed bucket',_bucket(b),'npt')
test('milestone preferred over plan',elapsed_from(planned_start_at=a-timedelta(days=53),origin_at=a,as_of=z)[0],1)
