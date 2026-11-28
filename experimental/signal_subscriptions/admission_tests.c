#include "signal_keys.h"
#include "j1939_key_queue.h"
#include "j1939_latest.h"
#include "policy.h"
#include "policy_other.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static const uint8_t sha[32]=SUB_GENERATED_CATALOG_SHA256;
static const uint8_t policy_sha[32]=j1939_admission_synthetic_POLICY_SHA256;
static const uint8_t other_sha[32]=j1939_admission_other_POLICY_SHA256;
static unsigned callbacks;static j1939_key_update_t last;
static j1939_key_context_t *queued_producer;static j1939_key_queue_t *queue;static j1939_latest_t *latest;
static void receive(void *user,const j1939_key_update_t *update){(void)user;++callbacks;last=*update;if(queue){assert(j1939_key_queue_push(queue,queued_producer,update)==0);assert(j1939_latest_put(latest,queued_producer,update)==0);}}
#define A SUB_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_SPEED
#define B SUB_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEB_SPEED
#define PRESSURE SUB_ID_SUBSCRIPTIONS_SYNTHETIC_PRESSURE_PRESSURE
static int init(j1939_key_context_t *c,j1939_sub_slot_t *base,j1939_key_slot_t *slots,
 const j1939_key_admission_t *p,const uint8_t *expected){
 return j1939_keys_init_with_admission(c,&generated_keys_catalog,sha,(j1939_key_layout_t){8,8,16},
  J1939_KEY_SOURCE_ADDRESS,0,NULL,0,base,slots,4,receive,NULL,p,expected);
}
static void missing_policy_rejects_without_mutation(void){
 unsigned logical;
 for(logical=0;logical<2;++logical){
  j1939_key_context_t c,before;j1939_sub_slot_t base[4],base_before[4];j1939_key_slot_t slots[4],slots_before[4];
  const j1939_key_mapping_t mapping[]={{1,700,11},{1,800,12}};
  const j1939_key_admission_t *policy=&j1939_admission_synthetic_policy;
  j1939_key_filter_t any={0,0,1,1},denied={1,logical?800u:12u,0,0};
  j1939_key_queue_metadata_t meta;j1939_key_queue_t q,q_before;j1939_key_record_t records[4],records_before[4],popped,popped_before;
  j1939_latest_t store,store_before;j1939_latest_slot_t values[4],values_before[4];j1939_latest_value_t value,value_before;
  uint8_t bytes[8]={0x40,0x1f,0,1,125,0,0,0};j1939_sub_frame_t frame={0x18ff010c,bytes,NULL,8,1};
  uint32_t token;uint16_t count=999;uint64_t generation=777;unsigned calls=callbacks;
  assert(j1939_keys_init_with_admission(&c,&generated_keys_catalog,sha,
   logical?(j1939_key_layout_t){2,10,20}:(j1939_key_layout_t){8,8,16},
   logical?J1939_KEY_LOGICAL_ECU:J1939_KEY_SOURCE_ADDRESS,logical?1:0,
   logical?mapping:NULL,logical?2:0,base,slots,4,receive,NULL,policy,policy_sha)==0);
  assert(j1939_keys_subscribe(&c,&c.identity,A,any,1,&token)==0);
  assert(j1939_keys_subscribe(&c,&c.identity,A,denied,2,&token)==0);
  memset(records,0xa5,sizeof records);
  assert(j1939_key_queue_metadata_init(&meta,&c)==0 && j1939_key_queue_init(&q,&meta,records,4)==0);
  assert(j1939_latest_init(&store,&c,values,4)==0);
  queued_producer=&c;queue=&q;latest=&store;
  c.admission=NULL;memcpy(&before,&c,sizeof c);memcpy(base_before,base,sizeof base);memcpy(slots_before,slots,sizeof slots);
  memcpy(&q_before,&q,sizeof q);memcpy(records_before,records,sizeof records);memcpy(&store_before,&store,sizeof store);memcpy(values_before,values,sizeof values);
  assert(c.identity.version==J1939_KEY_ADMITTED_VERSION);
  assert(j1939_keys_process(&c,1,&frame,&count)==J1939_KEY_ADMISSION_MISSING);
  /* A source absent from the logical map must still report missing POLICY. */
  frame.can_id=0x18ff010d;
  assert(j1939_keys_process(&c,1,&frame,&count)==J1939_KEY_ADMISSION_MISSING);
  assert(count==999 && callbacks==calls && !memcmp(&c,&before,sizeof c));
  assert(!memcmp(base,base_before,sizeof base) && !memcmp(slots,slots_before,sizeof slots));
  assert(q.count==0 && !memcmp(&q,&q_before,sizeof q) && !memcmp(records,records_before,sizeof records));
  assert(!memcmp(&store,&store_before,sizeof store) && !memcmp(values,values_before,sizeof values));
  memset(&popped,0xa5,sizeof popped);memcpy(&popped_before,&popped,sizeof popped);
  assert(j1939_key_queue_pop(&q,&popped,&generation)==J1939_SUB_NOT_FOUND && generation==777 && !memcmp(&popped,&popped_before,sizeof popped));
  memset(&value,0xa5,sizeof value);memcpy(&value_before,&value,sizeof value);
  assert(j1939_latest_get(&store,&c,&c.identity,A,1,logical?800:12,&value)==J1939_LATEST_NO_VALUE && !memcmp(&value,&value_before,sizeof value));
  c.admission=policy;memcpy(&before,&c,sizeof c);frame.can_id=0x18ff010c;
  assert(j1939_keys_process(&c,1,&frame,&count)==J1939_KEY_ADMISSION_DENIED && count==999 && callbacks==calls);
  assert(!memcmp(&c,&before,sizeof c) && !memcmp(base,base_before,sizeof base) && !memcmp(slots,slots_before,sizeof slots));
  assert(!memcmp(&q,&q_before,sizeof q) && !memcmp(records,records_before,sizeof records));
  assert(!memcmp(&store,&store_before,sizeof store) && !memcmp(values,values_before,sizeof values));
  queue=NULL;latest=NULL;queued_producer=NULL;
 }
 puts("PASS missing admitted policy: wildcard/denied-source filters, physical/logical modes, no mapping/callback/queue/latest mutation, restore still denies");
}
int main(void){
 j1939_key_context_t c={0},saved;j1939_sub_slot_t base[4];j1939_key_slot_t slots[4];
 j1939_key_filter_t any={0,0,1,1};uint32_t token;uint16_t count=999;
 uint8_t data[8]={0x40,0x1f,0,1,125,0,0,0};
 j1939_sub_timestamp_t ts={1234,9};j1939_sub_frame_t f={0x18ff010b,data,&ts,8,1};
 missing_policy_rejects_without_mutation();
 assert(init(&c,base,slots,NULL,policy_sha)==J1939_KEY_ADMISSION_MISSING && !c.catalog);
 assert(init(&c,base,slots,&j1939_admission_synthetic_policy,policy_sha)==0);
 assert(c.identity.version==2 && c.admission && c.identity.admission_sha256[0]==policy_sha[0]);
 assert(j1939_keys_subscribe(&c,&c.identity,A,any,1,&token)==0);
 assert(j1939_keys_subscribe(&c,&c.identity,B,any,2,&token)==0);
 assert(j1939_keys_subscribe(&c,&c.identity,PRESSURE,any,3,&token)==0);
 assert(j1939_keys_process(&c,1,&f,&count)==0 && count==1 && callbacks==1);
 assert(last.value.raw==8000 && last.value.engineering==1000 && !strcmp(last.value.unit,"rpm"));
 assert(last.value.timestamp.nanoseconds==1234 && last.value.timestamp.clock_id==9 && last.value.quality==0);
 f.can_id=0x18ff013e;assert(j1939_keys_process(&c,1,&f,&count)==0 && count==1 && callbacks==2);
 assert(last.signal_id==B && last.value.engineering==2000);
 saved=c;f.can_id=0x18ff010c;count=999;
 assert(j1939_keys_process(&c,1,&f,&count)==J1939_KEY_ADMISSION_DENIED && count==999 && callbacks==2 && !memcmp(&saved,&c,sizeof c));
 f.can_id=0x18ff013e;assert(j1939_keys_process(&c,2,&f,&count)==J1939_KEY_ADMISSION_DENIED && callbacks==2);
 f.can_id=0x18ff010b;assert(j1939_keys_process(&c,2,&f,&count)==0 && count==1 && callbacks==3);
 count=999;assert(j1939_keys_process(&c,3,&f,&count)==J1939_KEY_ADMISSION_DENIED && count==999);
 assert(j1939_keys_process(&c,4,&f,&count)==J1939_KEY_ADMISSION_MISSING && count==999);
 f.can_id=0x18ff02ff;data[0]=0;data[1]=50;assert(j1939_keys_process(&c,255,&f,&count)==0 && count==1 && callbacks==4);
 assert(last.domain==255 && last.source_identity==255 && last.value.engineering==95);
 /* PDU1 destination does not enter policy PGN; no subscriptions is legitimate. */
 f.can_id=0x18efaa0b;assert(j1939_keys_process(&c,1,&f,&count)==0 && count==0);
 f.can_id=0x18ef550c;count=999;assert(j1939_keys_process(&c,1,&f,&count)==J1939_KEY_ADMISSION_DENIED && count==999);
 f.can_id=0x18ff010b;f.size=1;assert(j1939_keys_process(&c,1,&f,&count)==J1939_SUB_INVALID && callbacks==4);f.size=8;
 /* Failed init never mutates an existing context or caller slot arrays. */
 {j1939_sub_slot_t before[4];j1939_key_slot_t keys_before[4];j1939_key_admission_t p=j1939_admission_synthetic_policy;
  j1939_key_admission_rule_t rules[2];saved=c;memcpy(before,base,sizeof base);memcpy(keys_before,slots,sizeof slots);
  rules[0]=rules[1]=p.rules[0];p.rules=rules;p.count=2;p.rules_hash=j1939_key_admission_hash(&p);
  assert(init(&c,base,slots,&p,policy_sha)==J1939_KEY_AMBIGUOUS);
  assert(!memcmp(&c,&saved,sizeof c) && !memcmp(base,before,sizeof base) && !memcmp(slots,keys_before,sizeof slots));
  p=j1939_admission_synthetic_policy;p.rules_hash^=1;assert(init(&c,base,slots,&p,policy_sha)==J1939_KEY_MISMATCH);
  p=j1939_admission_synthetic_policy;p.catalog_sha256[0]^=1;assert(init(&c,base,slots,&p,policy_sha)==J1939_KEY_MISMATCH);
  rules[0]=j1939_admission_synthetic_policy.rules[0];rules[0].domain=256;p=j1939_admission_synthetic_policy;p.rules=rules;p.count=1;p.rules_hash=j1939_key_admission_hash(&p);
  assert(init(&c,base,slots,&p,policy_sha)==J1939_SUB_INVALID);
  rules[0].domain=1;rules[0].pgn=0xef01;p.rules_hash=j1939_key_admission_hash(&p);assert(init(&c,base,slots,&p,policy_sha)==J1939_SUB_INVALID);
 }
 /* Same key/catalog with a changed policy must carry a changed identity. */
 {j1939_key_identity_t old=c.identity;j1939_sub_ref_t ref={0};uint32_t key;
  assert(j1939_key_pack(c.identity.layout,1,11,A,&key)==0);
  assert(init(&c,base,slots,&j1939_admission_other_policy,other_sha)==0);
  assert(!j1939_key_identity_equal(&old,&c.identity));
  assert(j1939_keys_decode(&c,&old,key,&ref)==J1939_KEY_MISMATCH && ref.metadata==NULL);
 }
 /* Logical IDs do not bypass physical-SA admission and need explicit maps. */
 {const j1939_key_mapping_t mapping[]={{1,700,11},{1,700,12},{1,800,62}};
  assert(j1939_keys_init_with_admission(&c,&generated_keys_catalog,sha,(j1939_key_layout_t){2,10,20},J1939_KEY_LOGICAL_ECU,1,
   mapping,3,base,slots,4,receive,NULL,&j1939_admission_synthetic_policy,policy_sha)==0);
  any=(j1939_key_filter_t){1,700,0,0};assert(j1939_keys_subscribe(&c,&c.identity,A,any,0,&token)==0);
  f.can_id=0x18ff010b;assert(j1939_keys_process(&c,1,&f,&count)==0 && count==1 && last.source_identity==700);
  f.can_id=0x18ff010c;count=999;assert(j1939_keys_process(&c,1,&f,&count)==J1939_KEY_ADMISSION_DENIED && count==999);
  f.can_id=0x18ff010b;assert(j1939_keys_process(&c,2,&f,&count)==J1939_KEY_MAPPING_MISSING && count==999);
  {const j1939_key_mapping_t duplicate[]={{1,700,11},{1,800,11}};saved=c;
   assert(j1939_keys_init_with_admission(&c,&generated_keys_catalog,sha,(j1939_key_layout_t){2,10,20},J1939_KEY_LOGICAL_ECU,1,
    duplicate,2,base,slots,4,receive,NULL,&j1939_admission_synthetic_policy,policy_sha)==J1939_KEY_AMBIGUOUS && !memcmp(&saved,&c,sizeof c));}
 }
 /* Legacy explicit initializer keeps the former unrestricted generic behavior. */
 assert(j1939_keys_init(&c,&generated_keys_catalog,sha,(j1939_key_layout_t){8,8,16},J1939_KEY_SOURCE_ADDRESS,0,NULL,0,base,slots,4,receive,NULL)==0);
 assert(!c.admission && c.identity.version==1);
 any=(j1939_key_filter_t){0,0,1,1};assert(j1939_keys_subscribe(&c,&c.identity,A,any,0,&token)==0);
 f.can_id=0x18ff010c;assert(j1939_keys_process(&c,1,&f,&count)==0 && count==1);
 /* Policy identity is retained by the existing queue/latest metadata binding. */
 {j1939_key_context_t old_context,new_context;j1939_sub_slot_t old_base[4],new_base[4];j1939_key_slot_t old_keys[4],new_keys[4];
  j1939_key_queue_metadata_t metadata;j1939_key_queue_t q;j1939_key_record_t records[2],record;
  j1939_latest_t store;j1939_latest_slot_t values[1];j1939_latest_value_t value;
  j1939_sub_ref_t ref={0};uint64_t generation;
  assert(init(&old_context,old_base,old_keys,&j1939_admission_synthetic_policy,policy_sha)==0);
  assert(init(&new_context,new_base,new_keys,&j1939_admission_other_policy,other_sha)==0);
  assert(j1939_keys_subscribe(&old_context,&old_context.identity,A,any,0,&token)==0);
  assert(j1939_key_queue_metadata_init(&metadata,&old_context)==0 && j1939_key_queue_init(&q,&metadata,records,2)==0);
  assert(j1939_latest_init(&store,&old_context,values,1)==0);
  queued_producer=&old_context;queue=&q;latest=&store;f.can_id=0x18ff010b;
  assert(j1939_keys_process(&old_context,1,&f,&count)==0 && count==1);
  queue=NULL;latest=NULL;
  assert(j1939_key_queue_pop(&q,&record,&generation)==0);
  assert(j1939_key_queue_descriptor(&q,generation,&record,&ref)==0 && ref.metadata==old_context.catalog->metadata);
  assert(j1939_latest_get(&store,&old_context,&old_context.identity,A,1,11,&value)==0 && value.raw==record.raw);
  assert(j1939_latest_get(&store,&old_context,&new_context.identity,A,1,11,&value)==J1939_KEY_MISMATCH);
  assert(!j1939_key_identity_equal(&metadata.identity,&new_context.identity));
  assert(sizeof(j1939_key_record_t)==40);
 }
 puts("PASS strict admission: generic/override, domains/wildcards, missing/deny, PDU1, logical mapping, identity and transactional rejection; legacy unchanged");
 return 0;
}
