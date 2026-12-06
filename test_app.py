import asyncio
from io import BytesIO

from fastapi.testclient import TestClient
import httpx
from PIL import Image
import pytest

from app import MAX_BODY_BYTES, MAX_FILE_BYTES, Settings, create_app

SERVICE_TOKEN = 'local-test-service-key-do-not-use-outside-tests'
COLAB_TOKEN = 'colab-private-test-key'
URL = 'https://colab.example/api/try-on'


def png(mode='RGBA', color=(255, 255, 255, 0)):
    image = Image.new(mode, (32, 48), color)
    if mode == 'RGBA':
        image.paste((255, 255, 255, 255), (5, 5, 25, 40))
    output = BytesIO()
    image.save(output, 'PNG')
    return output.getvalue()


PERSON = png('RGB', 'white')
GARMENT = png()
RESULT = png('RGB', 'blue')
FILES = {'person': ('person.png', PERSON, 'image/png'),
         'garment': ('garment.png', GARMENT, 'image/png')}


def settings(**changes):
    values = dict(_env_file=None, colab_try_on_url=URL, colab_api_token=COLAB_TOKEN,
                  internal_service_token='')
    values.update(changes)
    return Settings(**values)


def client_for(handler, **changes):
    return TestClient(create_app(settings(**changes), transport=httpx.MockTransport(handler)))


def test_two_images_and_alpha_forwarded_without_leaking_keys():
    seen = []
    def handler(request):
        seen.append(request)
        assert request.url == URL
        assert request.headers['X-API-Key'] == COLAB_TOKEN
        assert 'X-Service-Key' not in request.headers
        assert 'Authorization' not in request.headers
        assert request.headers['ngrok-skip-browser-warning'] == 'true'
        body = request.read()
        assert b'name="person"' in body and b'name="garment"' in body
        assert GARMENT in body, 'transparent PNG must be sent unchanged'
        return httpx.Response(200, content=RESULT,
            headers={'content-type':'image/png', 'X-Inference-Ms':'40.5'})
    with client_for(handler) as client:
        assert client.get('/health').json()['status'] == 'ok'
        response = client.post('/api/try-on', files=FILES)
        assert response.status_code == 200
        assert response.content == RESULT
        assert response.headers['X-Inference-Ms'] == '40.5'
        assert response.headers['cache-control'] == 'no-store'
        assert COLAB_TOKEN not in response.text and SERVICE_TOKEN not in response.text
        assert len(seen) == 1


def test_optional_service_key_is_not_forwarded_to_colab():
    def handler(request):
        assert request.url == URL
        assert 'X-Service-Key' not in request.headers
        assert 'Authorization' not in request.headers
        return httpx.Response(200, content=RESULT, headers={'content-type':'image/png'})
    with client_for(handler, internal_service_token=SERVICE_TOKEN) as client:
        response = client.post('/api/try-on',
            headers={'X-Service-Key': SERVICE_TOKEN, 'Authorization': 'Bearer ignored'}, files=FILES)
        assert response.status_code == 200


@pytest.mark.parametrize('headers', [{}, {'X-Service-Key':'wrong'}, {'Authorization':'Bearer jwt'}])
@pytest.mark.parametrize('path', ['/api/try-on', '/ready'])
def test_configured_service_key_blocks_unauthorized_calls(headers, path):
    seen = []
    def handler(request):
        seen.append(str(request.url))
        pytest.fail('Unauthorized request reached Colab')
    with client_for(handler, internal_service_token=SERVICE_TOKEN) as client:
        assert client.get('/health').status_code == 200
        if path == '/ready':
            response = client.get(path, headers=headers)
        else:
            response = client.post(path, files=FILES, headers=headers)
        assert response.status_code == 401
    assert not seen


@pytest.mark.parametrize('files,expected', [
    ({'person':('person.png',b'broken','image/png'),'garment':FILES['garment']},400),
    ({'person':('person.png',b'x'*(MAX_FILE_BYTES+1),'image/png'),'garment':FILES['garment']},413),
    ({'person':FILES['person']},422),
])
def test_invalid_input_is_rejected_before_colab(files, expected):
    def never(request):
        pytest.fail('Invalid input reached Colab')
    with client_for(never) as client:
        assert client.post('/api/try-on', files=files).status_code == expected


def test_total_body_limit_before_multipart_parse():
    with client_for(lambda req: pytest.fail('GPU called')) as client:
        response = client.post('/api/try-on', content=b'',
            headers={'content-length':str(MAX_BODY_BYTES+1)})
        assert response.status_code == 413


@pytest.mark.parametrize('upstream,expected', [(401,502),(403,502),(400,400),(413,413),
    (422,422),(429,503),(503,503),(500,502),(302,502)])
def test_upstream_errors_are_mapped(upstream, expected):
    with client_for(lambda req:httpx.Response(upstream, text=COLAB_TOKEN)) as client:
        response = client.post('/api/try-on', files=FILES)
        assert response.status_code == expected
        assert COLAB_TOKEN not in response.text


@pytest.mark.parametrize('response', [
    httpx.Response(200, text='not png', headers={'content-type':'image/png'}),
    httpx.Response(200, text='<html>ngrok</html>', headers={'content-type':'text/html'}),
])
def test_false_png_success_is_rejected(response):
    with client_for(lambda req:response) as client:
        assert client.post('/api/try-on', files=FILES).status_code == 502


@pytest.mark.parametrize('exception,status', [(httpx.ReadTimeout('timeout'),504),
    (httpx.ConnectError('offline'),503)])
def test_network_failure_is_not_retried(exception, status):
    calls = []
    def handler(req):
        calls.append(req)
        raise exception
    with client_for(handler) as client:
        assert client.post('/api/try-on', files=FILES).status_code == status
    assert len(calls) == 1


def test_ready_uses_origin_health_and_reports_model():
    def handler(request):
        assert str(request.url) == 'https://colab.example/health'
        return httpx.Response(200,json={'model_ready':True,'gpu':'Tesla T4'})
    with client_for(handler) as client:
        assert client.get('/ready').json()['gpu'] == 'Tesla T4'


def test_missing_config_keeps_health_but_blocks_generation():
    with client_for(lambda req:pytest.fail('network called'), colab_api_token='') as client:
        assert client.get('/health').json()['colab_configured'] is False
        assert client.post('/api/try-on', files=FILES).status_code == 503


def test_concurrent_request_rejected_and_slot_released():
    async def run():
        entered = asyncio.Event()
        release = asyncio.Event()
        async def handler(request):
            entered.set()
            await release.wait()
            return httpx.Response(200, content=RESULT, headers={'content-type':'image/png'})
        app = create_app(settings(), transport=httpx.MockTransport(handler))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://local') as client:
                first = asyncio.create_task(client.post('/api/try-on',files=FILES))
                await asyncio.wait_for(entered.wait(), timeout=3)
                second = await client.post('/api/try-on',files=FILES)
                assert second.status_code == 503 and second.headers['Retry-After'] == '3'
                release.set()
                assert (await first).status_code == 200
                assert (await client.post('/api/try-on',files=FILES)).status_code == 200
    asyncio.run(run())
