"""Local checkout evaluator. Launches an UNMODIFIED bot once per fresh-account job.

No POST replay, no CAPTCHA solving, no source changes, no container resets.
Use identical fresh-account workload in all conditions; earlier shared-account
pilots are a separate experiment and must not be pooled with this one.
"""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION = '1.0'
MODES = {'baseline':(False,False), 'rate_only':(True,False),
         'captcha_only':(False,True), 'combined':(True,True)}


def read_csv(path):
    if not path.exists():
        return []
    with path.open(newline='', encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def integer(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def classify(folder, timed_out=False):
    """Describe evidence, never equate every non-success with blocked checkout."""
    summaries = list(folder.glob('*/summary.json'))
    if len(summaries) > 1:
        raise RuntimeError('Multiple child summaries: ambiguous evidence')
    child_dirs = [p for p in folder.iterdir() if p.is_dir()]
    if len(child_dirs) > 1:
        raise RuntimeError('Multiple child evidence directories')
    child = child_dirs[0] if child_dirs else folder
    summary = json.loads(summaries[0].read_text(encoding='utf-8-sig')) if summaries else {}
    requests = read_csv(child/'requests.csv')
    attempts = read_csv(child/'attempts.csv')
    checkouts = [r for r in requests if r.get('method') == 'POST'
                 and r.get('path','').split('?')[0].endswith('/checkout')]
    codes = [integer(r.get('status_code')) for r in checkouts]
    verified = integer(summary.get('verified_orders'))
    confirmed = integer(summary.get('confirmed_orders'))
    if verified:
        outcome = 'verified_order'
    elif confirmed:
        outcome = 'confirmed_order_unverified'
    elif any(200 <= code < 300 for code in codes):
        outcome = 'checkout_2xx_unverified'
    elif checkouts and any(code == 0 or code >= 500 for code in codes):
        outcome = 'checkout_outcome_unknown'
    elif checkouts and all(400 <= code < 500 for code in codes):
        outcome = 'checkout_http_rejected'
    elif timed_out:
        outcome = 'job_timeout'
    elif attempts:
        outcome = 'purchase_preparation_failed'
    elif requests:
        outcome = 'setup_failed'
    else:
        outcome = 'execution_failed_no_request_evidence'
    return {'outcome':outcome, 'verified_orders':verified,
            'confirmed_orders':confirmed, 'purchase_attempt_rows':len(attempts),
            'checkout_posts':len(checkouts), 'checkout_statuses':','.join(map(str,codes)),
            'http_429_responses':sum(integer(r.get('status_code')) == 429 for r in requests),
            'http_403_responses':sum(integer(r.get('status_code')) == 403 for r in requests),
            'request_rows':len(requests), 'child_evidence':str(child)}


def protected_snapshot(root):
    result = {}
    for directory in (root/'src', root/'evaluation/bot_detector'):
        if directory.exists():
            for path in sorted(directory.rglob('*')):
                if path.is_file() and path.suffix != '.pyc' and '__pycache__' not in path.parts:
                    result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def policy_snapshot(root, mode):
    command = ['docker','compose','-f','docker-compose.yml','-f','compose.rate-limit.yml',
               'exec','-T','proxy','python','-']
    script = ('import config,json\n'
        'names="CAPTCHA_ALWAYS RATE_LIMIT CAPTCHA SCORING BLOCK CHECKOUT_GUARD RL_ADAPTIVE RATE BURST MIN_RATE".split()\n'
        'print(json.dumps({n:getattr(config,n,None) for n in names}))\n')
    result = subprocess.run(command,input=script,text=True,cwd=root,capture_output=True,check=True)
    policy = json.loads(result.stdout)
    expected_rate, expected_captcha = MODES[mode]
    if (policy['RATE_LIMIT'] is not expected_rate or policy['CAPTCHA'] is not expected_captcha
        or policy['CAPTCHA_ALWAYS'] is not expected_captcha
        or any(policy[k] is not False for k in ('SCORING','BLOCK','CHECKOUT_GUARD','RL_ADAPTIVE'))):
        raise RuntimeError('Server policy does not match isolated '+mode+' condition: '+str(policy))
    return policy


def launch_job(bot, folder, base_url, products, request_timeout, job_timeout):
    command = [sys.executable,str(bot),'--base-url',base_url,'--runs','1',
               '--items',str(len(products.split(','))),'--product-ids',products,
               '--delay','0','--timeout',str(request_timeout),'--output',str(folder)]
    folder.mkdir(parents=True,exist_ok=False)
    started = time.perf_counter()
    timed_out = False
    with (folder/'console.txt').open('w',encoding='utf-8') as stream:
        try:
            result = subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,
                                    timeout=job_timeout,check=False)
            code = result.returncode
        except subprocess.TimeoutExpired:
            # subprocess.run kills/waits for child; never replay its checkout.
            timed_out, code = True, -1
    record = classify(folder,timed_out)
    record.update(exit_code=code,job_timed_out=timed_out,
                  elapsed_seconds=round(time.perf_counter()-started,4))
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--condition',required=True,choices=MODES)
    p.add_argument('--jobs',type=int,default=10)
    p.add_argument('--product-ids',default='30,2')
    p.add_argument('--base-url',default='http://127.0.0.1:8080',
                   choices=['http://127.0.0.1:8080','http://localhost:8080'])
    p.add_argument('--request-timeout',type=int,default=20)
    p.add_argument('--job-timeout',type=int,default=180)
    p.add_argument('--output',default='evaluation/results/checkout_jobs')
    args = p.parse_args()
    if not 1 <= args.jobs <= 100 or not 1 <= args.request_timeout <= 120 or args.job_timeout <= args.request_timeout:
        p.error('Invalid job count or timeout settings')
    try:
        ids = [int(v) for v in args.product_ids.split(',')]
        if not 1 <= len(ids) <= 5 or len(set(ids)) != len(ids) or min(ids) < 1:
            raise ValueError()
    except ValueError:
        p.error('Use 1-5 distinct positive product IDs')
    root = Path.cwd()
    bot = root/'evaluation/bots/direct_api_purchase_bot.py'
    if not bot.exists():
        p.error('Run from the existing COMP3226 root, where evaluation/bots/direct_api_purchase_bot.py exists')
    # Verify flags before any account or purchase is attempted.
    policy = policy_snapshot(root,args.condition)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = root/args.output/(stamp+'_'+args.condition)
    output.mkdir(parents=True,exist_ok=False)
    manifest = vars(args).copy()
    manifest.update({'runner_version':VERSION,'workload':'one fresh account and one intended order per sequential job',
        'server_policy':policy,'python':sys.version,'bot_sha256':hashlib.sha256(bot.read_bytes()).hexdigest(),
        'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'note':'Fresh-account workload: do not pool with earlier one-account multi-order pilots.'})
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    before = protected_snapshot(root)
    (output/'protected_files_before.json').write_text(json.dumps(before,indent=2),encoding='utf-8')
    rows=[]
    started=time.perf_counter()
    try:
        for index in range(1,args.jobs+1):
            row=launch_job(bot,output/f'job_{index:03d}',args.base_url,args.product_ids,
                           args.request_timeout,args.job_timeout)
            row={'job':index,**row}
            rows.append(row)
            with (output/'jobs.csv').open('w',newline='',encoding='utf-8') as stream:
                writer=csv.DictWriter(stream,list(rows[0]));writer.writeheader();writer.writerows(rows)
            print(f"[{index}/{args.jobs}] {row['outcome']}; 429 responses={row['http_429_responses']}",flush=True)
            if row['outcome']=='execution_failed_no_request_evidence':
                print('Stopping: child produced no request evidence. Inspect its console, not a defence failure.',flush=True)
                break
    finally:
        totals=Counter(r['outcome'] for r in rows)
        summary={'condition':args.condition,'planned_jobs':args.jobs,'jobs_started':len(rows),
            'jobs_not_started':args.jobs-len(rows),'outcomes':dict(totals),
            'verified_orders':sum(r['verified_orders'] for r in rows),
            'confirmed_orders':sum(r['confirmed_orders'] for r in rows),
            'purchase_attempt_rows':sum(r['purchase_attempt_rows'] for r in rows),
            'checkout_posts':sum(r['checkout_posts'] for r in rows),
            'http_429_responses':sum(r['http_429_responses'] for r in rows),
            'http_403_responses':sum(r['http_403_responses'] for r in rows),
            'elapsed_seconds':round(time.perf_counter()-started,3),
            'warning':'Failed setup, transport errors and unverified orders are not proved blocked purchases.'}
        after = protected_snapshot(root)
        summary['protected_files_unchanged'] = before == after
        (output/'protected_files_after.json').write_text(json.dumps(after,indent=2),encoding='utf-8')
        (output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        print(json.dumps(summary,indent=2))
        print('Evidence:',output)
    return 0 if len(rows)==args.jobs else 2


if __name__=='__main__':
    try:
        sys.exit(main())
    except (subprocess.SubprocessError,RuntimeError,OSError,ValueError) as error:
        print('Evaluator error:',error,file=sys.stderr)
        sys.exit(1)
