"""MCP Server Full Integration Test"""
import asyncio
import sys
import os

os.environ['CLOUD_BASE_URL'] = 'http://1.12.224.119:8003'
sys.path.insert(0, '.')

async def test():
    from server import (login, whoami, list_models, check_balance,
                       video_create, video_status, video_download,
                       image_generate, video_analyze, chat)

    print('=' * 60)
    print(' MCP Server - Full Integration Test')
    print('=' * 60)
    results = {}

    # 1. Login
    username = os.environ.get('MCP_TEST_USERNAME')
    password = os.environ.get('MCP_TEST_PASSWORD')
    if not username or not password:
        print('Set MCP_TEST_USERNAME and MCP_TEST_PASSWORD before running live integration tests.')
        return
    print('\n[1/8] login(<configured user>, <configured password>)')
    r = await login(username, password)
    print(f'  => {r}')
    results['login'] = 'PASS' if '成功' in r or 'token' in r.lower() else 'FAIL'

    # 2. Whoami
    print('\n[2/8] whoami()')
    r = await whoami()
    print(f'  => {r}')
    results['whoami'] = 'PASS' if 'joshua' in r.lower() else 'FAIL'

    # 3. List models
    print('\n[3/8] list_models()')
    r = await list_models()
    print(f'  => {r[:400]}')
    results['list_models'] = 'PASS' if 'sora2' in r.lower() or 'video' in r.lower() else 'FAIL'

    # 4. Check balance
    print('\n[4/8] check_balance()')
    r = await check_balance()
    print(f'  => {r}')
    results['check_balance'] = 'PASS' if any(c.isdigit() for c in r) else 'FAIL'

    # 5. Chat
    print('\n[5/8] chat(hello)')
    r = await chat('just say OK, nothing else')
    print(f'  => {r[:300]}')
    results['chat'] = 'PASS' if r and '失败' not in r else 'FAIL'

    # 6. Image generate
    print('\n[6/8] image_generate(a cute cat)')
    r = await image_generate('a cute orange cat sitting on a desk', size='1024x1024', n=1)
    print(f'  => {r[:400]}')
    results['image_generate'] = 'PASS' if 'http' in r or '完成' in r or 'data:' in r else 'FAIL'

    # 7. Video create
    print('\n[7/8] video_create(sunset, sora2, 5s)')
    r = await video_create('A golden sunset over the ocean with gentle waves', model='sora2', seconds=5, size='1920x1080')
    print(f'  => {r[:400]}')
    results['video_create'] = 'PASS' if 'video_id=' in r else ('MAYBE' if '失败' not in r else 'FAIL')

    # Extract video_id for status
    vid = ''
    if 'video_id=' in r:
        vid = r.split('video_id=')[1].split(',')[0].split('\n')[0].strip()

    # 8. Video status
    print('\n[8/8] video_status')
    if vid:
        print(f'  video_id: {vid}')
        r = await video_status(vid)
        print(f'  => {r[:200]}')
        results['video_status'] = 'PASS' if '状态' in r or 'status' in r.lower() else 'FAIL'
    else:
        print('  SKIPPED (no video_id)')
        results['video_status'] = 'SKIP'

    # Summary
    print('\n' + '=' * 60)
    print(' SUMMARY')
    print('=' * 60)
    for k, v in results.items():
        icon = '[OK]' if v == 'PASS' else ('[??]' if v in ('MAYBE', 'SKIP') else '[XX]')
        print(f'  {icon} {k}: {v}')

    passed = sum(1 for v in results.values() if v == 'PASS')
    total = len(results)
    print(f'\n  Result: {passed}/{total} passed')

if __name__ == '__main__':
    asyncio.run(test())
