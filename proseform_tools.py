"""User-authored writing tools, stored with the writing library."""
import json
import re
from threading import RLock
from uuid import uuid4
from proseform_store import _write_atomic
from proseform_model import LocalModelError
from writing_suggestions import _complete, _list_of

class CustomTools:
    def __init__(self, folder):
        self.path=folder/'custom-tools.json'
        self.lock=RLock()
    def list(self):
        try:return json.loads(self.path.read_text())
        except FileNotFoundError:return []
    def save(self, data):
        title,instructions=data.get('title'),data.get('instructions')
        if not isinstance(title,str) or not title.strip() or len(title)>60:raise ValueError('Use a title of 1–60 characters.')
        if not isinstance(instructions,str) or not instructions.strip() or len(instructions)>3000:raise ValueError('Use instructions of 1–3,000 characters.')
        with self.lock:
            tools=self.list();key=data.get('id') or 'custom-'+uuid4().hex[:12]
            if not re.fullmatch(r'custom-[0-9a-f]{12}',key):raise ValueError('Choose a saved custom tool.')
            tools=[tool for tool in tools if tool['id']!=key]
            if len(tools)>=30:raise ValueError('Keep up to 30 custom tools.')
            tool={'id':key,'title':title.strip(),'instructions':instructions.strip()};tools.append(tool)
            _write_atomic(self.path,json.dumps(tools,ensure_ascii=False))
            return tool
    def run(self, model, data):
        tool=next((tool for tool in self.list() if tool['id']==data.get('kind')),None)
        if not tool:raise ValueError('This custom tool no longer exists.')
        selected,before,after=(data.get(key,'') for key in ('selected','before','after'))
        if any(not isinstance(value,str) for value in (selected,before,after)) or not selected.strip() or len(selected)>12000 or max(len(before),len(after))>240:raise ValueError('Highlight up to 12,000 characters with this tool.')
        count=1
        system=('Follow the user-authored writing-tool instructions below for the passage. Nearby text is context only. '
                'Return only the requested answer, without commentary about your process. Keep the output proportional to the task. '
                f'Return {count} option(s) in JSON as options, each with a text field. Do not include markdown fences.\nInstructions: '+tool['instructions'])
        request={'stream':False,'temperature':.4,'max_tokens':min(2048,max(500,len(selected.split())*3)),
                 'reasoning_effort':'none','response_format':_list_of('options',{'text':None},count),
                 'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps({'passage':selected,'before':before,'after':after},ensure_ascii=False)}]}
        response,_=_complete(model,request)
        try:
            parsed=json.loads(response['choices'][0]['message']['content']);items=[]
            # Local models can return syntactically valid JSON of the wrong
            # type. Never let that drop the HTTP connection or expose a trace.
            if not isinstance(parsed,dict) or not isinstance(parsed.get('options'),list):
                raise ValueError('Expected an object containing an options array.')
            for option in parsed['options']:
                text=option.get('text') if isinstance(option,dict) else None
                if isinstance(text,str) and text.strip() and len(text)<=16000 and text not in [x['text'] for x in items]:items.append({'text':text.strip()})
            if items:return {'kind':tool['id'],'items':items[:count]}
        except (ValueError,KeyError,TypeError,IndexError):pass
        raise LocalModelError('This tool did not return an answer. Try a shorter selection or clearer instructions.')
