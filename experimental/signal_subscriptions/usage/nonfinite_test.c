/* Test the tutorial's actual three serializers, not copies of their logic.
 * The existing redistributable Overflow.Value fixture has factor 1e308. */
#define main tutorial_main
#include "example.c"
#undef main
#include "nonfinite_policy.h"

int main(void) {
    static bank_t bank;
    static const uint8_t expected[32]=j1939_admission_nonfinite_POLICY_SHA256;
    uint8_t data[8]={0};
    j1939_sub_timestamp_t timestamp={1000,7};
    j1939_sub_frame_t frame={0x18ff060b,data,&timestamp,8,1};
    uint32_t token;
    unsigned raw,consumed=0;
    assert(j1939_keys_init_with_admission(&bank.context,&guide_a_keys_catalog,catalog_sha[0],
        (j1939_key_layout_t)GUIDE_A_KEYS_LAYOUT,J1939_KEY_SOURCE_ADDRESS,0,NULL,0,
        bank.subscriptions,bank.filters,1,receive,&bank,
        &j1939_admission_nonfinite_policy,expected)==0);
    assert(j1939_key_queue_metadata_init(&bank.metadata,&bank.context)==0);
    assert(j1939_key_queue_init(&bank.queue,&bank.metadata,bank.records,Q)==0);
    assert(j1939_latest_init(&bank.latest,&bank.context,bank.values,1)==0);
    assert(j1939_keys_subscribe(&bank.context,&bank.context.identity,
        GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_OVERFLOW_VALUE,
        (j1939_key_filter_t){1,11,0,0},0,&token)==0);
    for(raw=0;raw<=2;++raw) {
        uint16_t delivered=0;
        uint64_t generation;
        j1939_key_record_t record;
        j1939_latest_value_t value;
        data[0]=(uint8_t)raw;
        assert(j1939_keys_process(&bank.context,1,&frame,&delivered)==0 && delivered==1);
        assert(j1939_key_queue_pop(&bank.queue,&record,&generation)==0);
        assert(record.raw==raw);
        consume(&consumed,&bank.queue,&record,generation);
        assert(latest("overflow",&bank,&bank.context,
            GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_OVERFLOW_VALUE,NULL)==0);
        assert(j1939_latest_get(&bank.latest,&bank.context,&bank.context.identity,
            GUIDE_A_KEYS_ID_SUBSCRIPTIONS_SYNTHETIC_OVERFLOW_VALUE,1,11,&value)==0);
        assert(value.raw==raw && value.engineering_finite==(raw<2));
    }
    assert(bank.callbacks==3 && consumed==3 && !bank.queue.count);
    assert(!bank.error && !bank.dropped && !bank.latest_full);
    return 0;
}
