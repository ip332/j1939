#!/usr/bin/env python3
"""Host-only immutable source policy from generated catalog + explicit app config."""
import argparse
import hashlib
import json
from pathlib import Path
import re

def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate JSON key: '+key)
        result[key]=value
    return result

def integer(value, maximum, label):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(label + ' outside supported range')
    return value

def plan(catalog, config):
    if set(config) != {'version', 'rules'} or type(config['version']) is not int or config['version'] != 1:
        raise ValueError('expected policy version1 and explicit rules')
    sha=catalog['catalog_sha256']
    if not re.fullmatch('[0-9a-f]{64}',sha) or catalog['version']!=1:
        raise ValueError('unsupported catalog identity')
    domain_max=(1<<catalog['layout'][0])-1
    if not isinstance(config['rules'],list) or not config['rules']:
        raise ValueError('nonempty explicit rules required; missing rules never means allow-all')
    rules=[]
    for item in config['rules']:
        if set(item)!={'pgn','domain','sources'}:raise ValueError('rule requires pgn/domain/sources')
        pgn=integer(item['pgn'],0x1ffff,'PGN')
        if ((pgn>>8)&255)<240 and pgn&255:raise ValueError('PDU1 PGN must omit destination')
        domain=item['domain']
        if domain is not None:integer(domain,domain_max,'domain')
        sources=item['sources']
        if sources=='any':sources=list(range(256))
        elif not isinstance(sources,list):raise ValueError('sources must be explicit addresses or "any"')
        for source in sources:integer(source,255,'physical source address')
        if len(sources)!=len(set(sources)):raise ValueError('duplicate source address')
        for prior in rules:
            if prior['pgn']==pgn and (domain is None or prior['domain'] is None or prior['domain']==domain):
                raise ValueError('ambiguous overlapping domain/PGN rules')
        rules.append({'pgn':pgn,'domain':domain,'sources':sorted(sources)})
    rules.sort(key=lambda r:(r['pgn'],-1 if r['domain'] is None else r['domain']))
    canonical={'version':1,'catalog_sha256':sha,'rules':rules}
    digest=hashlib.sha256(json.dumps(canonical,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    h=14695981039346656037
    def number(value):
        nonlocal h
        for byte in value.to_bytes(8,'little'):h=((h^byte)*1099511628211)&((1<<64)-1)
    number(1);number(len(rules))
    for b in bytes.fromhex(sha):number(b)
    for rule in rules:
        bitmap=[0]*32
        for source in rule['sources']:bitmap[source//8]|=1<<(source%8)
        number(rule['pgn']);number(rule['domain'] or 0);number(int(rule['domain'] is None))
        for b in bitmap:number(b)
    return canonical,digest,h

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--catalog',required=True);ap.add_argument('--policy',required=True)
    ap.add_argument('--name',required=True);ap.add_argument('--out-prefix',required=True);args=ap.parse_args()
    if not re.fullmatch('[a-z][a-z0-9]*(?:_[a-z0-9]+)*',args.name) or len(args.name)>24:
        raise ValueError('profile name must be canonical lowercase snake_case, at most24 characters')
    config=json.loads(Path(args.policy).read_text(),object_pairs_hook=unique_object);catalog=json.loads(Path(args.catalog).read_text(),object_pairs_hook=unique_object)
    # Mixed-case macro/guard namespace is disjoint from uppercase catalog macros.
    # Lowercase policy objects end _policy; catalog objects always end _catalog.
    data,sha,fnv=plan(catalog,config);root='j1939_admission_'+args.name+'_policy';macro='j1939_admission_'+args.name+'_POLICY_SHA256'
    guard='j1939_generated_admission_profile_'+args.name+'_H'
    header='#ifndef '+guard+'\n#define '+guard+'\n#include "j1939_signal_keys.h"\n'
    header+='#define '+macro+' { '+','.join('0x'+sha[i:i+2] for i in range(0,64,2))+' }\n'
    header+='extern const j1939_key_admission_t '+root+';\n#endif\n'
    source='#include "'+Path(args.out_prefix).name+'.h"\nstatic const j1939_key_admission_rule_t rules[]={\n'
    for rule in data['rules']:
        bitmap=[0]*32
        for address in rule['sources']:bitmap[address//8]|=1<<(address%8)
        source+=' {'+str(rule['pgn'])+'u,'+str(rule['domain'] or 0)+'u,'+str(int(rule['domain'] is None))+'u,{'+','.join(str(b) for b in bitmap)+'}},\n'
    source+='};\nconst j1939_key_admission_t '+root+'={rules,'+str(len(data['rules']))+'u,1u,UINT64_C(0x'+format(fnv,'016x')+'),{'+','.join('0x'+data['catalog_sha256'][i:i+2] for i in range(0,64,2))+'},{'+','.join('0x'+sha[i:i+2] for i in range(0,64,2))+'}};\n'
    # Validate the complete plan before touching any output (I/O failures remain explicit).
    for suffix,text in [('.h',header),('.c',source),('.json',json.dumps(dict(data,sha256=sha,rules_hash=format(fnv,'016x')),indent=2)+'\n')]:
        Path(args.out_prefix+suffix).write_text(text)

if __name__=='__main__':main()
