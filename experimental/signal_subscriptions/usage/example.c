/* Runnable host tutorial: the decoder/stores allocate nothing; stdio may allocate. */
#include "guide_a_keys.h"
#include "guide_b_keys.h"
#include "guide_a_policy.h"
#include "guide_b_policy.h"
#include "j1939_latest.h"
#include <assert.h>
#include <float.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#define N 5
#define Q 8

typedef struct {
    j1939_key_context_t context;
    j1939_sub_slot_t subscriptions[N];
    j1939_key_slot_t filters[N];
    j1939_key_queue_metadata_t metadata;
    j1939_key_queue_t queue;
    j1939_key_record_t records[Q];
    j1939_latest_t latest;
    j1939_latest_slot_t values[N];
    uint32_t tokens[N];
    unsigned callbacks, dropped, latest_full;
    int error;
} bank_t;
static const uint8_t catalog_sha[2][32]={GUIDE_A_KEYS_CATALOG_SHA256,GUIDE_B_KEYS_CATALOG_SHA256};
static const uint8_t policy_sha[2][32]={j1939_admission_guide_a_POLICY_SHA256,j1939_admission_guide_b_POLICY_SHA256};
static const uint32_t ids[2][N]={
    {GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_SPEED,
     GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_TEMPERATURE,
     GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_LOAD,
     GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEB_SPEED,
     GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_PRESSURE_PRESSURE},
    {GUIDE_B_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_SPEED,
     GUIDE_B_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_TEMPERATURE,
     GUIDE_B_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEA_LOAD,
     GUIDE_B_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_ENGINEB_SPEED,
     GUIDE_B_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_PRESSURE_PRESSURE}};
static void text(const char *s) {
    const unsigned char *p=(const unsigned char *)s;
    if(!s){fputs("null",stdout);return;}
    putchar('"');
    for(;*p;++p) {
        if(*p=='"' || *p=='\\'){putchar('\\');putchar(*p);}
        else if(*p<32)printf("\\u%04x",(unsigned)*p);
        else putchar(*p);
    }
    putchar('"');
}
/* JSON has no infinity or NaN. Keep raw bits even when conversion is non-finite. */
static void engineering_json(double value) {
    if(value>=-DBL_MAX && value<=DBL_MAX)printf("%.17g",value);
    else fputs("null",stdout);
}
static void sha(const uint8_t *s) {unsigned i;putchar('"');for(i=0;i<32;++i)printf("%02x",s[i]);putchar('"');}
static void status(const char *name,int code) {
    fputs("{\"type\":\"status\",\"case\":",stdout);text(name);printf(",\"status\":%d}\n",code);
}
/* One callback for every registration. Queue/latest accept only this live update
 * pointer, before this callback returns. Neither retains the descriptor per event. */
static void receive(void *user,const j1939_key_update_t *u) {
    bank_t *b=user;int result;const j1939_sub_update_t *v=&u->value;
    ++b->callbacks;
    result=j1939_key_queue_push(&b->queue,&b->context,u);
    if(result==J1939_SUB_FULL)++b->dropped;else if(result)b->error=result;
    result=j1939_latest_put(&b->latest,&b->context,u);
    if(result==J1939_SUB_FULL)++b->latest_full;else if(result)b->error=result;
    fputs("{\"type\":\"update\",\"catalog\":",stdout);sha(b->context.identity.catalog_sha256);
    printf(",\"key\":%"PRIu32",\"signal_id\":%"PRIu32",\"tag\":%"PRIu32
           ",\"domain\":%"PRIu32",\"source\":%"PRIu32",\"pgn\":%"PRIu32
           ",\"raw\":\"%"PRIu64"\",\"signed_raw\":",u->packed_key,u->signal_id,v->tag,u->domain,u->source_identity,v->pgn,v->raw);
    if(v->is_signed)printf("\"%"PRId64"\"",v->signed_raw);else fputs("null",stdout);
    fputs(",\"engineering\":",stdout);engineering_json(v->engineering);
    fputs(",\"unit\":",stdout);text(v->unit);
    fputs(",\"timestamp_ns\":",stdout);if(v->has_timestamp)printf("\"%"PRIu64"\"",v->timestamp.nanoseconds);else fputs("null",stdout);
    fputs(",\"clock_id\":",stdout);if(v->has_timestamp)printf("%"PRIu32,v->timestamp.clock_id);else fputs("null",stdout);
    printf(",\"quality\":%u}\n",(unsigned)v->quality);
}
/* Descriptor borrowed from THIS queue's bank, never from the active bank. */
static void consume(void *user,j1939_key_queue_t *q,const j1939_key_record_t *r,uint64_t generation) {
    j1939_sub_ref_t ref;const j1939_signal_t *signal;uint16_t index;unsigned *total=user;
    assert(j1939_key_queue_descriptor(q,generation,r,&ref)==0);
    index=ref.metadata->signal_definitions[ref.signal_definition].signal_index;
    signal=&ref.metadata->db->signals[index];++*total;
    fputs("{\"type\":\"drain\",\"catalog\":",stdout);sha(q->metadata->identity.catalog_sha256);
    printf(",\"generation\":\"%"PRIu64"\",\"key\":%"PRIu32",\"raw\":\"%"PRIu64"\",\"engineering\":",
           generation,r->packed_key,r->raw);
    engineering_json(j1939_signal_phys(signal,r->raw));fputs(",\"unit\":",stdout);
    text(j1939_signal_unit(ref.metadata,index));puts("}");
}
static void init(bank_t *b,unsigned which) {
    const j1939_key_catalog_t *catalogs[]={&guide_a_keys_catalog,&guide_b_keys_catalog};
    const j1939_key_admission_t *policies[]={&j1939_admission_guide_a_policy,&j1939_admission_guide_b_policy};
    unsigned i;
    assert(j1939_keys_init_with_admission(&b->context,catalogs[which],catalog_sha[which],
        (j1939_key_layout_t)GUIDE_A_KEYS_LAYOUT,J1939_KEY_SOURCE_ADDRESS,0,NULL,0,
        b->subscriptions,b->filters,N,receive,b,policies[which],policy_sha[which])==0);
    assert(j1939_key_queue_metadata_init(&b->metadata,&b->context)==0);
    assert(j1939_key_queue_init(&b->queue,&b->metadata,b->records,Q)==0);
    assert(j1939_latest_init(&b->latest,&b->context,b->values,N)==0);
    for(i=0;i<N;++i) {
        /* Generic definition on any admitted/routed source, exact override on62. */
        j1939_key_filter_t f={1,0,0,1};
        if(i==3){f.source=62;f.any_source=0;}
        assert(j1939_keys_subscribe(&b->context,&b->context.identity,ids[which][i],f,i,&b->tokens[i])==0);
    }
}
static int latest(const char *name,const bank_t *b,const j1939_key_context_t *active,
                  uint32_t id,const j1939_latest_freshness_t *policy) {
    j1939_latest_value_t out,saved;int result;
    memset(&out,0xa5,sizeof out);memcpy(&saved,&out,sizeof out);
    result=j1939_latest_get_with_policy(&b->latest,active,&active->identity,id,1,11,policy,&out);
    if(result)assert(!memcmp(&out,&saved,sizeof out));
    fputs("{\"type\":\"latest\",\"case\":",stdout);text(name);printf(",\"status\":%d",result);
    if(!result){printf(",\"raw\":\"%"PRIu64"\",\"engineering\":",out.raw);engineering_json(out.engineering);fputs(",\"unit\":",stdout);text(out.unit);}
    puts("}");return result;
}
int main(void) {
    static bank_t banks[2];j1939_key_pair_t pair;
    uint8_t engine[8]={0x40,0x1f,0xfe,1,125,255,0,0};
    const uint8_t pressure[8]={0,50,0,0,0,0,0,0};
    j1939_sub_timestamp_t timestamp={1000,7};
    j1939_sub_frame_t frame={0x18ff010b,engine,&timestamp,8,1};
    j1939_latest_freshness_t fresh={{1005,7},5};
    uint16_t n;unsigned i,total=0;uint32_t token=999;int result;
    for(i=0;i<2;++i)init(&banks[i],i);
    assert(!memcmp(ids[0],ids[1],sizeof ids[0])); /* deliberately reused IDs */
    assert(memcmp(catalog_sha[0],catalog_sha[1],32));
    assert(j1939_key_pair_init(&pair,&banks[0].queue,&banks[0].context,&banks[1].queue,&banks[1].context)==0);
    for(i=0;i<2;++i) {
        const j1939_key_identity_t *id=&banks[i].context.identity;
        printf("{\"type\":\"binding\",\"bank\":%u,\"catalog\":",i);sha(id->catalog_sha256);
        fputs(",\"policy\":",stdout);sha(id->admission_sha256);
        printf(",\"version\":%"PRIu32",\"layout\":[%u,%u,%u],\"source_mode\":%u,\"source_namespace\":\"%"PRIu64"\",\"mapping_hash\":\"%016"PRIx64"\"}\n",
               id->version,id->layout.domain_bits,id->layout.source_bits,id->layout.signal_bits,id->source_mode,id->source_namespace,id->mapping_hash);
    }
    result=j1939_keys_subscribe(&banks[0].context,&banks[0].context.identity,ids[0][0],(j1939_key_filter_t){1,11,0,0},99,&token);
    assert(result==J1939_SUB_FULL && token==999);status("subscription-full",result);
    assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==3);
    engine[3]=0;assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==2);engine[3]=1;
    frame.can_id=0x18ff013e;assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==1);
    frame.can_id=0x18ff020b;frame.data=pressure;assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==1);
    frame.can_id=0x18ff010c;frame.data=engine;n=999;
    result=j1939_key_pair_process(&pair,1,&frame,&n);assert(result==J1939_KEY_ADMISSION_DENIED && n==999);status("denied-source",result);
    frame.can_id=0x18ff010b;
    result=j1939_key_pair_process(&pair,9,&frame,&n);assert(result==J1939_KEY_ADMISSION_MISSING && n==999);status("missing-rule",result);
    frame.size=7;result=j1939_key_pair_process(&pair,1,&frame,&n);assert(result==J1939_SUB_INVALID && n==999);status("short-frame",result);frame.size=8;
    frame.extended=0;frame.can_id=100;frame.size=1;
    result=j1939_key_pair_process(&pair,1,&frame,&n);assert(result==J1939_SUB_UNSUPPORTED && n==999);status("standard-frame",result);
    frame=(j1939_sub_frame_t){0x18ff010b,engine,&timestamp,8,1};
    assert(banks[0].callbacks==7 && banks[0].queue.count==7);
    assert(j1939_key_pair_switch(&pair)==0);
    assert(latest("wrong-catalog",&banks[0],&banks[1].context,ids[1][0],NULL)==J1939_KEY_MISMATCH);
    assert(latest("not-observed",&banks[1],&banks[1].context,ids[1][4],NULL)==J1939_LATEST_NO_VALUE);
    assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==3);
    result=j1939_key_pair_switch(&pair);assert(result==J1939_SUB_BUSY);status("third-switch",result);
    assert(j1939_key_pair_drain(&pair,2,consume,&total,&n)==0 && n==2);
    assert(j1939_key_pair_drain(&pair,UINT16_MAX,consume,&total,&n)==0 && n==8 && total==10);
    assert(latest("age-boundary",&banks[1],&banks[1].context,ids[1][0],&fresh)==0);
    fresh.now.nanoseconds=1006;assert(latest("stale",&banks[1],&banks[1].context,ids[1][0],&fresh)==J1939_LATEST_STALE);
    fresh.now.nanoseconds=1000;fresh.max_age_ns=0;assert(latest("zero-age",&banks[1],&banks[1].context,ids[1][0],&fresh)==0);
    fresh.now.clock_id=8;assert(latest("clock-mismatch",&banks[1],&banks[1].context,ids[1][0],&fresh)==J1939_LATEST_CLOCK_MISMATCH);
    fresh.now.clock_id=7;fresh.now.nanoseconds=999;assert(latest("time-reversed",&banks[1],&banks[1].context,ids[1][0],&fresh)==J1939_LATEST_TIME_REVERSED);
    frame.timestamp=NULL;assert(j1939_key_pair_process(&pair,1,&frame,NULL)==0);
    assert(latest("no-timestamp",&banks[1],&banks[1].context,ids[1][0],&fresh)==J1939_LATEST_NO_TIMESTAMP);
    assert(latest("unchecked",&banks[1],&banks[1].context,ids[1][0],NULL)==0);
    assert(j1939_key_pair_drain(&pair,UINT16_MAX,consume,&total,&n)==0 && n==3);
    frame.timestamp=&timestamp;
    for(i=0;i<3;++i)assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==3);
    assert(banks[1].queue.count==Q && banks[1].dropped==1 && banks[1].queue.dropped==1);
    status("queue-drop-newest",(int)banks[1].dropped);
    assert(j1939_key_pair_drain(&pair,UINT16_MAX,consume,&total,&n)==0 && n==8);
    assert(j1939_keys_unsubscribe(&banks[1].context,banks[1].tokens[2])==0);
    assert(j1939_key_pair_process(&pair,1,&frame,&n)==0 && n==2);
    assert(latest("unsubscribed-retained",&banks[1],&banks[1].context,ids[1][2],NULL)==0);
    assert(j1939_latest_forget(&banks[1].latest,&banks[1].context,&banks[1].context.identity,ids[1][2],1,11)==0);
    assert(latest("forgotten",&banks[1],&banks[1].context,ids[1][2],NULL)==J1939_LATEST_NO_VALUE);
    assert(j1939_key_pair_drain(&pair,UINT16_MAX,consume,&total,&n)==0 && n==2);
    assert(!banks[0].error && !banks[1].error && !banks[0].latest_full && !banks[1].latest_full);
    printf("{\"type\":\"done\",\"callbacks\":%u,\"drained\":%u,\"dropped\":%u,\"bank_bytes\":%zu,\"caller_storage_bytes\":%zu}\n",
           banks[0].callbacks+banks[1].callbacks,total,banks[1].dropped,sizeof(bank_t),sizeof(banks)+sizeof(pair));
    return 0;
}
