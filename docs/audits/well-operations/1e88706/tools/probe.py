"""Disposable SQLite only. From backend run PYTHONPATH=.:tests ../.venv/bin/python -m pytest -q ../docs/audits/well-operations/1e88706/tools/probe.py"""
import os
if os.environ.get('TEST_DATABASE_URL') or os.environ.get('DATABASE_URL'):
    raise RuntimeError('Use only a clean local test environment')
from test_operations_workflow import (fresh_database, TestClient, app, login, configured_well, good, OPS, SessionLocal, Well)
from app.core.database import engine
if engine.dialect.name != 'sqlite':
    raise RuntimeError('Expected SQLite')

def test_two_scopes_and_stale_draft():
    with TestClient(app) as c:
        h=login(c)
        folder=configured_well(c,h,'SAMPLE-1')
        with SessionLocal() as db:
            db.get(Well,folder['well_id']).completion_config_status='configured'
            db.commit()
        data=dict(folder, report_date='2026-04-01')
        path=OPS+'/reports'
        a=good(c.post(path,headers=h,json=data))
        b=good(c.post(path,headers=h,json=dict(data,scope='completion',report_type='DCR')))
        assert a['id']!=b['id'] and b['scope']=='completion'
        assert c.post(path,headers=h,json=data).status_code==409
        item=path+'/'+a['id']
        stamp=good(c.get(item,headers=h))['updated_at']
        def change(value):
            return c.put(item,headers=h,json={'expected_updated_at':stamp,'report':{'remarks':value}})
        good(change('first'))
        assert change('second').status_code==409
        assert good(c.get(item,headers=h))['remarks']=='first'

def test_study_keeps_items():
    with TestClient(app) as c:
        h=login(c)
        folder=configured_well(c,h,'SAMPLE-2')
        plan=good(c.post(OPS+'/plans',headers=h,json=dict(folder,label='Study')))
        path=OPS+'/plans/'+plan['id']
        rows=[dict(sequence_no=i+1,description='Drill ahead',planned_hours='2') for i in range(200)]
        good(c.put(path+'/items',headers=h,json=rows))
        before=good(c.get(path,headers=h))
        assert good(c.post(path+'/study',headers=h,json={'items':rows[:3]}))['summary']
        after=good(c.get(path,headers=h))
        assert len(before['items'])==200 and before['items']==after['items']

import pytest
@pytest.mark.parametrize('enabled',[True,False])
def test_overrun_and_historical_activity(enabled):
    from test_operations_sequence_codes import _well,_programme,_report,_items
    from app.models.operations import OpsPlanItem,OpsSettings
    from app.models.master_data import Activity
    from app.schemas.operations import OpsSettingsIn
    with TestClient(app) as c:
        h=login(c)
        rig,well=_well(c,h)
        cfg=good(c.get(OPS+'/settings',headers=h))
        data={k:cfg[k] for k in OpsSettingsIn.model_fields}
        data['sequence_auto_confirm_overrun']=enabled
        good(c.put(OPS+'/settings',headers=h,json=data))
        plan=_programme(c,h,well,[dict(sequence_no=1,description='Drill surface hole',planned_hours='12')])
        item=_items(c,h,plan)[0]
        report=_report(c,h,rig,well,[('Drill surface hole',14,'PT','1')])
        with SessionLocal() as db:
            row=db.get(OpsPlanItem,item['id'])
            assert (row.close_source=='system-overrun')==enabled
            db.get(Activity,report['blocks'][0]['activity_id']).is_deleted=True
            db.commit()
        saved=good(c.get(OPS+'/reports/'+report['id'],headers=h))
        assert saved['blocks'][0]['classification']==report['blocks'][0]['classification']
        assert saved['status']=='submitted'

def test_multiday():
    from openpyxl import Workbook
    from datetime import date,time
    from io import BytesIO
    from app.services.operations.workbooks import daily_workbook
    wb=Workbook()
    ws=wb.active
    ws.append(['Date','From','To','Activity','Depth (m)'])
    for d in (1,2):ws.append([date(2026,3,d),time(2),time(4),'Drill',100*d])
    stream=BytesIO()
    wb.save(stream)
    wb.close()
    parsed=daily_workbook(stream.getvalue(),date(2026,3,2))
    assert len(parsed['blocks'])==1 and parsed['depth_end_m']==200
