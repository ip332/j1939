/* Host output sketch, no network/RTOS. Decoder/context storage is caller-owned. */
#include "text_keys.h"
#include "text_policy.h"
#include <inttypes.h>
#include <stdio.h>
static const uint8_t expected_catalog[32]=TEXT_KEYS_CATALOG_SHA256;
static const uint8_t expected_policy[32]=j1939_admission_text_demo_POLICY_SHA256;
static void string(const char *s){const unsigned char *p=(const unsigned char*)s;putchar('"');
 for(;*p;++p){if(*p=='"'||*p=='\\'){putchar('\\');putchar(*p);}else if(*p<32)printf("\\u%04x",(unsigned)*p);else putchar(*p);}putchar('"');}
static void hex(const uint8_t *p){unsigned i;for(i=0;i<32;++i)printf("%02x",p[i]);}
static void receive(void *user,const j1939_key_update_t *u){
 const j1939_db_metadata_t *m=u->value.selection.metadata;const j1939_signal_t *s=u->value.signal;uint16_t i;const char *label=NULL;(void)user;
 for(i=0;i<s->enum_count;++i){const j1939_enum_t *e=&m->db->enums[s->enum_begin+i];if(e->value==u->value.raw)label=m->db->strings+e->name_off;}
 printf("{\"type\":\"observation\",\"signal\":");string(m->db->strings+m->signal_definitions[u->value.selection.signal_definition].name_off);
 printf(",\"raw\":\"%"PRIu64"\",\"engineering\":%.17g,\"unit\":",u->value.raw,u->value.engineering);string(u->value.unit);
 printf(",\"label\":");if(label)string(label);else printf("null");
 printf(",\"key\":%"PRIu32",\"domain\":%"PRIu32",\"source\":%"PRIu32",\"timestamp_ns\":\"%"PRIu64"\",\"clock_id\":%"PRIu32",\"quality\":\"unknown\"}\n",u->packed_key,u->domain,u->source_identity,u->value.timestamp.nanoseconds,u->value.timestamp.clock_id);
}
int main(void){
 j1939_key_context_t context;j1939_sub_slot_t base[2];j1939_key_slot_t slots[2];uint32_t token;
 const uint32_t ids[]={TEXT_KEYS_ID_TEXT_TEXT_TEMPERATURE,TEXT_KEYS_ID_TEXT_TEXT_STATE};unsigned i;
 j1939_key_filter_t filter={1,0,0,1};uint8_t data[8]={244,1,1};j1939_sub_timestamp_t ts={123,7};j1939_sub_frame_t frame={0x18ff200b,data,&ts,8,1};
 int status=j1939_keys_init_with_admission(&context,&text_keys_catalog,expected_catalog,(j1939_key_layout_t){8,8,16},J1939_KEY_SOURCE_ADDRESS,0,NULL,0,base,slots,2,receive,NULL,&j1939_admission_text_demo_policy,expected_policy);
 if(status)return 1;
 printf("{\"type\":\"experimental-admitted-binding\",\"version\":2,\"catalog_sha256\":\"");hex(context.identity.catalog_sha256);
 printf("\",\"admission_sha256\":\"");hex(context.identity.admission_sha256);
 printf("\",\"layout\":[8,8,16],\"source_mode\":0,\"source_namespace\":\"0\",\"mapping_hash\":\"%016"PRIx64"\"}\n",context.identity.mapping_hash);
 for(i=0;i<2;++i)if(j1939_keys_subscribe(&context,&context.identity,ids[i],filter,i,&token))return 2;
 if(j1939_keys_process(&context,1,&frame,NULL))return 3;
 frame.can_id=0x18ff200c;
 if(j1939_keys_process(&context,1,&frame,NULL)!=J1939_KEY_ADMISSION_DENIED)return 4;
 return 0;
}
