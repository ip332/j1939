#!/usr/bin/env python3
"""Synthetic UTF-8 and admission contract probes, no capture or Quarry inputs.
Run after run_tests.py --build-dir DIR with --build-dir DIR and matching CC.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--build-dir',required=True);args=ap.parse_args()
    base=Path(args.build_dir).resolve();b=base/'text-admission';b.mkdir(exist_ok=True)
    compiler=base/'dbc_compiler';python=os.environ.get('MODEL_PYTHON',sys.executable)
    env=dict(os.environ,PYTHONPATH=str(base),ASAN_OPTIONS='abort_on_error=1',UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
    commands=[]
    def run(cmd,okay=True):
        cmd=list(map(str,cmd));commands.append(cmd)
        p=subprocess.run(cmd,env=env,capture_output=True,text=True)
        if (p.returncode==0)!=okay:raise AssertionError(shlex.join(cmd)+'\n'+p.stdout+p.stderr)
        return p
    cc=shlex.split(os.environ.get('CC','cc'))
    flags=['-std=c11','-O2','-Wall','-Wextra','-Werror','-pedantic','-fsanitize=address,undefined','-fno-omit-frame-pointer',
        '-I'+str(ROOT/'j1939_parser'),'-I'+str(HERE),'-I'+str(b),'-I'+str(base)]
    fixture=ROOT/'tests/dbc/subscriptions_text.dbc';dbc=b/'text.dbc';dbc.write_bytes(fixture.read_bytes())
    run([compiler,'-in',dbc,'-name','text','-c_path',b/'text.c','-c-metadata'])
    run([compiler,'-in',dbc,'-model_path',b/'text.textproto'])
    run([python,HERE/'generate_keys.py','--model',b/'text.textproto','--database',b/'text.c','--metadata-symbol','text_metadata','--out-prefix',b/'text_keys','--catalog-name','text_keys'])
    old=[(b/name).read_bytes() for name in ['text.c','text.h','text.textproto','text_keys.c','text_keys.json']]
    run([compiler,'-in',dbc,'-name','text','-c_path',b/'text.c','-c-metadata']);run([compiler,'-in',dbc,'-model_path',b/'text.textproto'])
    run([python,HERE/'generate_keys.py','--model',b/'text.textproto','--database',b/'text.c','--metadata-symbol','text_metadata','--out-prefix',b/'text_keys','--catalog-name','text_keys'])
    assert old==[(b/name).read_bytes() for name in ['text.c','text.h','text.textproto','text_keys.c','text_keys.json']]
    manifest=json.loads((b/'text_keys.json').read_text());signals={v['signal']['name']:v for v in manifest['signals']}
    assert signals['Temperature']['signal']['unit']=='°C' and signals['State']['signal']['unit']=='µm' and signals['Distance']['signal']['unit']=='μm é7'
    assert [v['label'] for v in signals['State']['signal']['enums']]==['arrêt','運転😀7']
    # Emit ASCII-only C test source: expected UTF-8 is numeric bytes, no source charset assumptions.
    def array(text):return ','.join(str(v) for v in text.encode()+b'\0')
    source='''#include "text_keys.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static const unsigned char unit[]={UNIT},label[]={LABEL};
static const uint8_t sha[32]=TEXT_KEYS_CATALOG_SHA256;
static unsigned calls;
static void receive(void *user,const j1939_key_update_t *u){(void)user;++calls;assert(u->value.raw==500 && u->value.engineering==10);assert(!memcmp(u->value.unit,unit,sizeof unit));}
int main(void){j1939_key_context_t c;j1939_sub_slot_t base[1];j1939_key_slot_t slots[1];uint32_t token;uint16_t n;
 uint8_t bytes[8]={244,1,1};j1939_sub_frame_t f={0x18ff200b,bytes,NULL,8,1};j1939_key_filter_t any={0,0,1,1};
 assert(j1939_keys_init(&c,&text_keys_catalog,sha,(j1939_key_layout_t){8,8,16},J1939_KEY_SOURCE_ADDRESS,0,NULL,0,base,slots,1,receive,NULL)==0);
 assert(j1939_keys_subscribe(&c,&c.identity,TEMP_ID,any,0,&token)==0);
 assert(j1939_keys_process(&c,0,&f,&n)==0 && calls==1 && n==1);
 {const j1939_key_entry_t *entry=&text_keys_catalog.entries[STATE_ID];const j1939_db_metadata_t *m=text_keys_catalog.metadata;
 const j1939_signal_t *s=&m->db->signals[m->signal_definitions[entry->signal_definition].signal_index];
 assert(s->enum_count==2);assert(!memcmp(m->db->strings+m->db->enums[s->enum_begin+1].name_off,label,sizeof label));}
 puts("PASS UTF-8 units/enum bytes, generated C and subscription engineering display");return 0;}
'''.replace('UNIT',array('°C')).replace('LABEL',array('運転😀7')).replace('TEMP_ID',str(signals['Temperature']['id'])).replace('STATE_ID',str(signals['State']['id']))
    (b/'text_test.c').write_text(source)
    runtime=[HERE/'j1939_subscriptions.c',HERE/'j1939_signal_keys.c',ROOT/'j1939_parser/j1939_db.c']
    for signedness in ['-fsigned-char','-funsigned-char']:
        exe=b/('text_test'+signedness);run(cc+flags+[signedness,b/'text_test.c',b/'text.c',b/'text_keys.c']+runtime+['-o',exe]);print(run([exe]).stdout,end='')
    # Same basename with NFC vs NFD must retain distinct bytes/identities, no normalization.
    original=dbc.read_bytes();first_sha=manifest['catalog_sha256']
    dbc.write_bytes(original.replace('é7'.encode(),'e\u03017'.encode()))
    run([compiler,'-in',dbc,'-name','text','-c_path',b/'text.c','-c-metadata']);run([compiler,'-in',dbc,'-model_path',b/'text.textproto'])
    run([python,HERE/'generate_keys.py','--model',b/'text.textproto','--database',b/'text.c','--metadata-symbol','text_metadata','--out-prefix',b/'text_keys','--catalog-name','text_keys'])
    changed=json.loads((b/'text_keys.json').read_text());assert changed['catalog_sha256']!=first_sha
    assert next(e for e in changed['signals'] if e['signal']['name']=='Distance')['signal']['unit']=='μm e\u03017'
    # Malformed bytes/escapes/identifiers reject before any model/C output write.
    template=b'BO_ 2566856715 Text: 8 ECU\n SG_ Value : 0|8@1+ (1,0) [0|255] "UNIT" ECU\n'
    bad_units=[b'\x80',b'\xb0',b'\xc0\xaf',b'\xe0\x80\x80',b'\xed\xa0\x80',b'\xf4\x90\x80\x80',b'\xf5\x80\x80\x80',b'\xe2\x82',b'\xe2(\xa1',b'\x00',b'\x01',b'\r',b'\x1f',b'\x7f',b'\\',b'bad\\"quote']
    invalid=[template.replace(b'UNIT',u) for u in bad_units]+[template.replace(b'Text:', 'Téxt:'.encode()),b'\xef\xbb\xbf'+template]
    for contents in invalid:
        dbc.write_bytes(contents)
        for mode,output in [(['-model_path',b/'invalid.textproto'],b/'invalid.textproto'),(['-name','bad','-c_path',b/'invalid.c','-c-metadata'],b/'invalid.c')]:
            output.write_text('sentinel');result=run([compiler,'-in',dbc]+mode,False);assert 'model-v1:' in result.stderr and output.read_text()=='sentinel'
    # Control diagnostics must describe the actual quoted/unquoted location.
    for control in [0,1,13,31,127]:
        dbc.write_bytes(template.replace(b'UNIT',b'x'+bytes([control])+b'y'))
        for mode in ['model','c']:
            outputs=[b/'control.textproto'] if mode=='model' else [b/'control.c',b/'control.h',b/'control.pgn']
            for output in outputs:output.write_text('unchanged '+output.name)
            arguments=['-model_path',outputs[0]] if mode=='model' else ['-name','control','-c_path',outputs[0],'-c-metadata','-pgn_path',outputs[2]]
            rejection=run([compiler,'-in',dbc]+arguments,False)
            assert '0x%02X'%control in rejection.stderr and 'in quoted descriptive text' in rejection.stderr
            assert ('DEL byte' if control==127 else 'ASCII control byte') in rejection.stderr
            assert all(output.read_text()=='unchanged '+output.name for output in outputs)
    dbc.write_bytes(template+b'\x01')
    rejection=run([compiler,'-in',dbc,'-model_path',b/'control.textproto'],False)
    assert 'outside quoted descriptive text' in rejection.stderr and '0x01' in rejection.stderr
    assert (b/'control.textproto').read_text()=='unchanged control.textproto'
    conflict=b/'conflict.dbc'
    conflict.write_text('BO_ 2566856715 First: 8 ECU\n SG_ Value : 0|8@1+ (1,0) [0|255] "é" ECU\nBO_ 2566856716 Second: 8 ECU\n SG_ Value : 0|8@1+ (1,0) [0|255] "e\u0301" ECU\n')
    targets=[b/'conflict.c',b/'conflict.h',b/'conflict.pgn']
    for target in targets:target.write_text('unchanged '+target.name)
    rejection=run([compiler,'-in',conflict,'-name','conflict','-c_path',targets[0],'-c-metadata','-pgn_path',targets[2]],False)
    assert 'cannot collapse distinct units' in rejection.stderr
    for text in ['First.Value','Second.Value','BO_ 2566856715','BO_ 2566856716','conflict.dbc:2','conflict.dbc:4',r'"\xC3\xA9"',r'"e\xCC\x81"']:
        assert text in rejection.stderr,(text,rejection.stderr)
    assert all(target.read_text()=='unchanged '+target.name for target in targets)
    # Exact numeric text is also interpretation: equal doubles are insufficient.
    for field,first,second in [('scale','1','1.0'),('offset','0','+0'),('minimum','0','00'),('maximum','255','0255')]:
        def signal(value):
            values={'scale':'1','offset':'0','minimum':'0','maximum':'255'};values[field]=value
            return ' SG_ Value : 0|8@1+ ('+values['scale']+','+values['offset']+') ['+values['minimum']+'|'+values['maximum']+'] "unit" ECU\n'
        conflict.write_text('BO_ 2566856715 First: 8 ECU\n'+signal(first)+'BO_ 2566856716 Second: 8 ECU\n'+signal(second))
        rejection=run([compiler,'-in',conflict,'-name','conflict','-c_path',targets[0],'-c-metadata','-pgn_path',targets[2]],False)
        assert all(text in rejection.stderr for text in ['First.Value','Second.Value',field+' ', '"'+first+'"','"'+second+'"'])
        assert all(target.read_text()=='unchanged '+target.name for target in targets)
    print('PASS malformed UTF-8/control diagnostics and byte-exact two-definition conflicts; model/C/header/PGN outputs unchanged on rejection')
    # Source admission generator: real catalog plus explicit redistributable app policy.
    policy=json.loads((ROOT/'tests/dbc/subscription_admission.json').read_text());config=b/'base-policy.json';config.write_text(json.dumps(policy))
    cmd=[python,HERE/'generate_admission.py','--catalog',base/'signal_keys.json','--policy',config,'--name','synthetic','--out-prefix',b/'policy']
    run(cmd);before=[(b/('policy'+ext)).read_bytes() for ext in ['.h','.c','.json']];run(cmd);assert before==[(b/('policy'+ext)).read_bytes() for ext in ['.h','.c','.json']]
    profile=json.loads((b/'policy.json').read_text()) # same-prefix JSON output now holds manifest
    config=b/'input-policy.json';policy['rules'][0]['sources'].append(12);config.write_text(json.dumps(policy))
    run([python,HERE/'generate_admission.py','--catalog',base/'signal_keys.json','--policy',config,'--name','other','--out-prefix',b/'policy_other'])
    assert json.loads((b/'policy_other.json').read_text())['sha256']!=profile['sha256']
    invalid=[{'version':1,'rules':[]},{'version':1,'rules':[{'pgn':65281,'domain':None,'sources':'any'},{'pgn':65281,'domain':1,'sources':[11]}]},
        {'version':1,'rules':[{'pgn':65281,'domain':1,'sources':[256]}]}, {'version':1,'rules':[{'pgn':65281,'domain':256,'sources':[11]}]},
        {'version':1,'rules':[{'pgn':61185,'domain':1,'sources':[11]}]}, {'version':1,'rules':[{'pgn':65281,'domain':False,'sources':[11]}]}]
    for data in invalid:
        config.write_text(json.dumps(data));output=b/'rejected';result=run([python,HERE/'generate_admission.py','--catalog',base/'signal_keys.json','--policy',config,'--name','synthetic','--out-prefix',output],False)
        assert not any(b.glob('rejected.*'))
    config.write_text('{"version":1,"rules":[],"rules":[{"pgn":65281,"domain":1,"sources":"any"}]}')
    run([python,HERE/'generate_admission.py','--catalog',base/'signal_keys.json','--policy',config,'--name','synthetic','--out-prefix',b/'duplicate_key'],False)
    assert not any(b.glob('duplicate_key.*'))
    for name in ['Foo','foo-bar','foo__bar','_foo','a'*25]:
        run([python,HERE/'generate_admission.py','--catalog',base/'signal_keys.json','--policy',config,'--name',name,'--out-prefix',b/'bad_name'],False);assert not any(b.glob('bad_name.*'))
    # Catalog/policy public namespaces must coexist, even with adversarial names.
    namespace=b/'namespace';namespace.mkdir(exist_ok=True)
    minimal=namespace/'minimal.dbc'
    minimal.write_text('BO_ 2566856715 M: 8 ECU\n SG_ V : 0|8@1+ (1,0) [0|255] "" ECU\n')
    run([compiler,'-in',minimal,'-name','nsdb','-c_path',namespace/'nsdb.c','-c-metadata'])
    run([compiler,'-in',minimal,'-model_path',namespace/'nsdb.textproto'])
    config.write_text(json.dumps({'version':1,'rules':[{'pgn':0xff20,'domain':None,'sources':'any'}]}))
    catalogs=['j1939_admission','j1939_generated','foo']
    profiles=['catalog','id','policy_sha256','h','j1939_admission','j1939_generated']
    includes=[];checks=[];sources=[namespace/'nsdb.c'];manifests=[]
    for i,name in enumerate(catalogs):
        prefix=namespace/('k'+str(i))
        run([python,HERE/'generate_keys.py','--model',namespace/'nsdb.textproto','--database',namespace/'nsdb.c','--metadata-symbol','nsdb_metadata','--catalog-name',name,'--out-prefix',prefix])
        includes.append('#include "'+prefix.name+'.h"');sources.append(prefix.with_suffix('.c'))
        checks.append('assert('+name+'_catalog.count==1);')
        manifests.append(json.loads(prefix.with_suffix('.json').read_text()))
    for i,name in enumerate(profiles):
        prefix=namespace/('p'+str(i))
        cmd=[python,HERE/'generate_admission.py','--catalog',namespace/'k0.json','--policy',config,'--name',name,'--out-prefix',prefix]
        run(cmd);before=[prefix.with_suffix(ext).read_bytes() for ext in ['.h','.c','.json']]
        run(cmd);assert before==[prefix.with_suffix(ext).read_bytes() for ext in ['.h','.c','.json']]
        includes.append('#include "'+prefix.name+'.h"');sources.append(prefix.with_suffix('.c'))
        checks.append('assert(j1939_admission_'+name+'_policy.count==1);')
        checks.append('{const uint8_t digest[32]=j1939_admission_'+name+'_POLICY_SHA256;assert(!memcmp(digest,j1939_admission_'+name+'_policy.sha256,32));}')
    consumer=namespace/'consumer.c'
    consumer.write_text('\n'.join(includes)+'\n#include <assert.h>\n#include <string.h>\nint main(void){'+''.join(checks)+'return 0;}\n')
    # Opposite include order also exercises guards rather than accidental suppression.
    for reverse in [False,True]:
        if reverse:consumer.write_text('\n'.join(reversed(includes))+'\n#include <assert.h>\n#include <string.h>\nint main(void){'+''.join(checks)+'return 0;}\n')
        exe=namespace/('consumer'+str(int(reverse)))
        run(cc+flags+['-I'+str(namespace),consumer]+sources+[ROOT/'j1939_parser/j1939_db.c','-o',exe]);run([exe])
    print('PASS namespace coexistence: 3 catalogs, 6 policies, both include orders, compile/link/run')
    exe=b/'admission_tests';run(cc+flags+[HERE/'admission_tests.c',b/'policy.c',b/'policy_other.c',base/'subscriptions.c',base/'signal_keys.c',HERE/'j1939_key_queue.c',HERE/'j1939_latest.c']+runtime+['-o',exe]);print(run([exe]).stdout,end='')
    cxx=shlex.split(os.environ.get('CXX','c++'))
    for source in [b/'text.c',b/'policy.c']:
        run(cxx+['-x','c++','-std=c++14','-Wall','-Wextra','-Werror','-pedantic','-I'+str(ROOT/'j1939_parser'),'-I'+str(HERE),'-I'+str(b),*(['-include',str(b/'text.h')] if source.name=='text.c' else []),'-c',source,'-o',str(source)+'.cpp.o'])
    config.write_text(json.dumps({'version':1,'rules':[{'pgn':0xff20,'domain':1,'sources':[11]}]}))
    run([python,HERE/'generate_admission.py','--catalog',b/'text_keys.json','--policy',config,'--name','text_demo','--out-prefix',b/'text_policy'])
    example=b/'text_admission_example'
    run(cc+flags+[HERE/'text_admission_example.c',b/'text.c',b/'text_keys.c',b/'text_policy.c']+runtime+['-o',example])
    output=run([example]).stdout;values=[json.loads(line) for line in output.splitlines()]
    assert values[0]['version']==2 and values[0]['admission_sha256']==json.loads((b/'text_policy.json').read_text())['sha256']
    assert [(v['raw'],v['engineering'],v['unit'],v['label']) for v in values[1:]]==[('500',10,'°C',None),('1',1,'µm','運転😀7')]
    assert all(v['timestamp_ns']=='123' and v['clock_id']==7 and v['quality']=='unknown' for v in values[1:])
    print('PASS shared-callback JSON UTF-8/enum labels, exact raw strings and catalog/policy binding; denied source has no observation')
    (b/'commands.json').write_text(json.dumps(commands,indent=2));print('Synthetic text/admission contract PASS')
if __name__=='__main__':main()
