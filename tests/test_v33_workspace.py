from datetime import date, timedelta

from fastapi.testclient import TestClient

from qianshao.api.app import create_app
from qianshao.models import ClientProject, ClientProjectCheck, Event
from qianshao.services import auth
from qianshao.rules import today


def test_workspace_tasks_are_private_open_and_ordered(session):
    users=[auth.create_user(session, name, 'test-password-1', role='client') for name in ['alice','bob']]
    projects=[ClientProject(user_id=u.id,name=u.username,country='GHA',industry='energy') for u in users]
    session.add_all(projects);session.flush()
    archived=ClientProject(user_id=users[0].id,name='archived',country='GHA',industry='energy',stage='archived')
    session.add(archived);session.flush()
    for project,title,due,status in [
        (projects[0],'Later',date.today()+timedelta(days=2),'open'),
        (projects[0],'First',date.today(),'open'),
        (projects[0],'No date',None,'watching'),
        (projects[0],'Finished',date.today(),'done'),
        (projects[1],'BOB PRIVATE',date.today(),'open'),
        (archived,'ARCHIVED',date.today(),'open'),
    ]:
        session.add(ClientProjectCheck(project_id=project.id,title=title,due_date=due,status=status))
    session.commit()
    with TestClient(create_app(),headers={'X-QS':'1'}) as client:
        assert client.get('/api/member/overview').status_code==401
        assert client.post('/api/auth/login',json={'username':'alice','password':'test-password-1'}).status_code==200
        response=client.get('/api/member/overview');assert response.status_code==200
        data=response.json()
        assert [x['title'] for x in data['tasks']]==['First','Later','No date']
        assert all(x['project_id']==projects[0].id for x in data['tasks'])
        assert data['as_of'].endswith('Z')
        assert data['notices']==[]
        assert 'BOB PRIVATE' not in response.text and 'ARCHIVED' not in response.text


def test_radar_search_uses_all_fields_and_treats_wildcards_literally(session):
    auth.create_user(session,'analyst','test-password-1',role='analyst')
    for title,summary in [('Ghana water works','Accra municipal procurement'),('Other notice','Kenya power')]:
        session.add(Event(title=title,summary=summary,country='GHA',countries=['GHA'],kind='opportunity',
                          industry='infrastructure',event_date=today(),last_development_at=today()))
    session.commit()
    with TestClient(create_app(),headers={'X-QS':'1'}) as client:
        client.post('/api/auth/login',json={'username':'analyst','password':'test-password-1'})
        for query in ['ghana','ACCRA','  water  ']:
            response=client.get('/api/radar',params={'q':query})
            assert response.status_code==200
            assert [x['title'] for x in response.json()['items']]==['Ghana water works']
            assert response.json()['totals']['all']==2
        assert client.get('/api/radar',params={'q':'%'}).json()['items']==[]
        assert client.get('/api/radar',params={'q':'x'*201}).status_code==422
