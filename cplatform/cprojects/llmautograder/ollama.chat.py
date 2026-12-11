import argparse, json, urllib.request, urllib.error
p=argparse.ArgumentParser(description='Interactive remote Ollama chat')
p.add_argument('model'); p.add_argument('--port',type=int,default=11434); p.add_argument('--ctx',type=int,default=4096)
a=p.parse_args(); base=f'http://127.0.0.1:{a.port}'
try:
    with urllib.request.urlopen(base+'/api/tags',timeout=10) as r: models=[m['name'] for m in json.load(r)['models']]
except Exception as e: p.exit(1,f'Connection failed: {e}\n')
if a.model not in models: p.exit(1,'Model not available. Available: '+', '.join(models)+'\n')
print(f'Connected to {base} using {a.model}\n/bye exits, /clear resets history, /help shows commands.')
history=[]
while True:
    try: prompt=input('\nYou: ').strip()
    except (EOFError,KeyboardInterrupt): break
    if prompt in ('/bye','/exit','/quit'): break
    if prompt=='/clear': history.clear(); print('History cleared.'); continue
    if prompt=='/help': print('/bye, /clear, /help'); continue
    if not prompt: continue
    messages=history+[{'role':'user','content':prompt}]
    req=urllib.request.Request(base+'/api/chat',data=json.dumps({'model':a.model,'messages':messages,'stream':True,'options':{'num_ctx':a.ctx}}).encode(),headers={'Content-Type':'application/json'})
    answer=[]; done=False
    print('Assistant: ',end='',flush=True)
    try:
        with urllib.request.urlopen(req,timeout=300) as r:
            for line in r:
                obj=json.loads(line)
                if obj.get('error'): raise RuntimeError(obj['error'])
                token=obj.get('message',{}).get('content',''); answer.append(token); print(token,end='',flush=True)
                if obj.get('done'): done=True; break
        if not done: raise RuntimeError('Stream ended before completion')
        history=messages+[{'role':'assistant','content':''.join(answer)}]
    except KeyboardInterrupt: print('\nResponse interrupted.')
    except Exception as e: print(f'\nRequest failed: {e}')
    print()
print('\nChat closed. Remote job unchanged.')
