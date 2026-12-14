"""Preservation and integration checks for the pinned GitHub main plus IP limiter."""
import ast
import base64
import csv
import hashlib
import json
import sys
import tempfile
import time
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import config
import limiter as rate_module
import mouse
import proxy
import scoring
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer


def auth(user):
    payload=base64.urlsafe_b64encode(json.dumps({'data':{'id':user}}).encode()).decode().rstrip('=')
    return {'Authorization':'Bearer x.'+payload+'.test-label'}


class MainPreservation(unittest.TestCase):
    def test_main_files_models_and_browser_code_preserved(self):
        manifest=json.loads((ROOT/'docs/rate_limiting/main_preservation.json').read_text())
        for name,expected in manifest['unchanged_tracked_files'].items():
            with self.subTest(path=name):
                data=(ROOT/name).read_bytes()
                if name in manifest['text_files_lf_normalized']:
                    data=data.replace(b'\r\n',b'\n')
                self.assertEqual(hashlib.sha256(data).hexdigest(),expected)
        tree=ast.parse((ROOT/'src/proxy.py').read_text())
        for node in tree.body:
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in manifest['proxy_functions']:
                self.assertEqual(hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest(),manifest['proxy_functions'][node.name])
            if isinstance(node,ast.Assign):
                for target in node.targets:
                    if isinstance(target,ast.Name) and target.id in manifest['browser_scripts']:
                        self.assertEqual(hashlib.sha256(ast.literal_eval(node.value).encode()).hexdigest(),manifest['browser_scripts'][target.id])
        legacy=next(n for n in ast.parse((ROOT/'src/limiter.py').read_text()).body if isinstance(n,ast.ClassDef) and n.name=='Limiter')
        self.assertEqual(hashlib.sha256(ast.dump(legacy,include_attributes=False).encode()).hexdigest(),manifest['legacy_limiter_class'])

    def test_existing_request_rf_predictor_callable(self):
        # Compatibility invocation only; not an accuracy or calibration claim.
        key='integration-unit-test-rf'
        scoring.all_requests[key]=deque((time.monotonic()-i,'GET','/rest/products/search') for i in (4,3,2,1))
        try:
            self.assertIsNotNone(scoring._load_rf())
            value=scoring.request_rf_score(key)
            self.assertTrue(0<=value<=1)
        finally:
            scoring.all_requests.pop(key,None)
            scoring.shopping_actions.pop(key,None)


class MainIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg=patch.multiple(config,LOG_DIR=Path(self.tmp.name)/'proxy',MOUSE_DIR=Path(self.tmp.name)/'mouse',
            SCORING=False,BLOCK=False,CHECKOUT_GUARD=False,CAPTCHA=False,CAPTCHA_ALWAYS=False,
            RATE_LIMIT=True,RL_ADAPTIVE=False,TURNSTILE_SITE_KEY='',TURNSTILE_SECRET_KEY='')
        self.cfg.start()
        self.admit=patch.object(proxy,'ip_limiter',rate_module.AdmissionLimiter(
            rate=1e-6,burst=2,min_rate=1e-6,adaptive=False,idle_ttl=3000000,max_keys=100))
        self.admit.start()
        self.legacy=patch.object(proxy,'limiter',rate_module.Limiter());self.legacy.start()
        self.score=patch.object(scoring,'bot_score',return_value=0.0);self.score_mock=self.score.start()
        self.observe=patch.object(scoring,'on_request');self.observe_mock=self.observe.start()
        self.captcha=patch.object(proxy.captcha,'verify_turnstile',new_callable=AsyncMock)
        self.captcha_mock=self.captcha.start();self.captcha_mock.return_value=False
        upstream=web.Application()
        async def reply(request):
            if request.path=='/':return web.Response(text='<html><body>Juice Shop test page</body></html>',content_type='text/html')
            return web.json_response({'ok':True})
        upstream.router.add_route('*','/{tail:.*}',reply)
        self.up=TestServer(upstream);await self.up.start_server()
        self.upcfg=patch.object(config,'UPSTREAM',str(self.up.make_url('/')).rstrip('/'));self.upcfg.start()
        app=web.Application();app.cleanup_ctx.append(proxy.setup);app.cleanup_ctx.append(mouse.setup)
        app.router.add_post(mouse.URL,mouse.collect);app.router.add_route('*','/{tail:.*}',proxy.handle)
        self.client=TestClient(TestServer(app));await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close();await self.up.close()
        for p in (self.upcfg,self.captcha,self.observe,self.score,self.legacy,self.admit,self.cfg):p.stop()
        self.tmp.cleanup()

    async def call(self,method,path,**kwargs):
        async with self.client.request(method,path,**kwargs) as r:
            return r.status,await r.text(),dict(r.headers)

    def records(self):
        with next((Path(self.tmp.name)/'proxy').glob('*.csv')).open(newline='') as f:
            return list(csv.DictReader(f))

    async def test_default_low_risk_checkout_does_not_require_captcha(self):
        config.CAPTCHA=True
        self.assertEqual((await self.call('POST','/rest/basket/1/checkout'))[0],200)
        self.captcha_mock.assert_not_awaited()

    async def test_score_triggered_captcha_required_response_preserved(self):
        config.CAPTCHA=True;config.SCORING=True;self.score_mock.return_value=.8
        status,body,_=await self.call('POST','/rest/basket/1/checkout')
        self.assertEqual(status,403);self.assertTrue(json.loads(body)['captcha_required'])
        self.assertEqual(self.records()[-1]['action'],'captcha_required')

    async def test_high_risk_block_takes_precedence_over_captcha(self):
        config.CAPTCHA=True;config.BLOCK=True;config.SCORING=True;self.score_mock.return_value=.95
        self.assertEqual((await self.call('POST','/rest/basket/1/checkout'))[0],403)
        self.captcha_mock.assert_not_awaited();self.assertEqual(self.records()[-1]['action'],'blocked')

    async def test_evaluation_only_force_captcha_switch(self):
        config.CAPTCHA=True;config.CAPTCHA_ALWAYS=True
        status,body,_=await self.call('POST','/rest/basket/1/checkout')
        self.assertEqual(status,403);self.assertTrue(json.loads(body)['captcha_required'])

    async def test_captcha_preserves_legacy_reset_without_refreshing_ip_budget(self):
        config.CAPTCHA=True;config.CAPTCHA_ALWAYS=True;self.captcha_mock.return_value=True
        with patch.object(proxy.limiter,'reset',wraps=proxy.limiter.reset) as reset:
            statuses=[(await self.call('POST','/rest/basket/1/checkout',headers=auth(11)))[0] for _ in range(3)]
            self.assertEqual(statuses,[200,200,429]);self.assertEqual(reset.call_count,2)
            reset.assert_called_with('user-11')
        self.assertEqual(self.captcha_mock.await_count,2)

    async def test_user_labels_distinct_ip_budget_shared_and_arrivals_logged(self):
        statuses=[(await self.call('GET','/rest/admin/application-version',headers=auth(i)))[0] for i in (1,2,3)]
        self.assertEqual(statuses,[200,200,429])
        records=self.records();self.assertEqual([r['session'] for r in records],['user-1','user-2','user-3'])
        self.assertEqual(len({r['rate_limit_key'] for r in records}),1)
        self.assertEqual([int(r['arrival_seq']) for r in records],[1,2,3])
        self.assertTrue(all(r['received_at'] for r in records))
        # Current main's request/RF/telemetry hook must see rejected arrivals too.
        self.assertEqual(self.observe_mock.call_count,3)
        self.assertEqual(self.observe_mock.call_args.args[0]['status'],429)

    async def test_mouse_collection_remains_available_after_api_budget_exhausted(self):
        for _ in range(2):await self.call('GET','/api/Quantitys/')
        with patch.object(scoring,'on_mouse') as observe:
            points=[{'x':1,'y':2,'t':123}]
            status,_,_=await self.call('POST','/proxy/mouse',json={'points':points,'width':800,'height':600},headers=auth(11))
            self.assertEqual(status,200);observe.assert_called_once_with('user-11',points)
        path=next((Path(self.tmp.name)/'mouse').glob('*.jsonl'))
        row=json.loads(path.read_text().strip());self.assertEqual(row['session'],'user-11')

    async def test_mouse_and_dynamic_captcha_browser_scripts_preserved(self):
        status,body,_=await self.call('GET','/')
        self.assertEqual(status,200);self.assertIn('new MouseReader(0)',body);self.assertNotIn('turnstile/v0/api.js',body)
        config.CAPTCHA=True;config.TURNSTILE_SITE_KEY='test-sitekey'
        _,body,_=await self.call('GET','/')
        self.assertIn('new MouseReader(0)',body);self.assertIn('turnstile/v0/api.js',body);self.assertIn('captcha_required',body)

    async def test_existing_checkout_guard_is_still_called(self):
        config.CHECKOUT_GUARD=True
        with patch.object(proxy.checkout_guard,'checkout',new_callable=AsyncMock) as guard:
            guard.return_value=(web.json_response({'error':'duplicate'},status=409),'duplicate_checkout')
            self.assertEqual((await self.call('POST','/rest/basket/1/checkout'))[0],409)
            guard.assert_awaited_once()
            self.assertEqual(self.records()[-1]['action'],'duplicate_checkout')


if __name__=='__main__':unittest.main()
