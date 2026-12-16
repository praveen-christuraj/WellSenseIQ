"""Synthetic service-only volume profile. No live data or app writes."""
from datetime import datetime,timedelta
from time import perf_counter
from sqlalchemy import create_engine, event, insert
from sqlalchemy.orm import Session
from app.core.database import Base
from app.models.operations import OpsDailyReport as Report,OpsActivityBlock as Block
from app.services.operations.analytics import dashboard
db=create_engine('sqlite://')
Base.metadata.create_all(db)
calls=[]
event.listen(db,'before_cursor_execute',lambda *args:calls.append(1))
for n in [10,100,1000]:
    with Session(db) as s:
        days=[datetime(2020,1,1)+timedelta(days=i) for i in range(n)]
        s.execute(insert(Report),[dict(id=str(i),well_id='synthetic',organization_id='test',report_date=d.date(),status='submitted',period_start_at=d,period_end_at=d+timedelta(days=1)) for i,d in enumerate(days)])
        s.execute(insert(Block),[dict(report_id=str(i),organization_id='test',sequence_no=j+1,started_at=d+timedelta(hours=6*j),ended_at=d+timedelta(hours=6*(j+1)),duration_minutes=360,classification='Planned',allocation='PT',is_productive=True) for i,d in enumerate(days) for j in range(4)])
        for rep in range(3):
            calls.clear()
            start=perf_counter()
            result=dashboard(s,'test')
            ms=(perf_counter()-start)*1000
            assert result['kpis']['total_logged_hours']==24*n
            print(n,n*4,rep+1,len(calls),round(ms,1),result['kpis']['total_logged_hours'])
            del result
            s.expunge_all()
