"""Validate the sealed, anonymous study using read-only checks. No scanner imports."""
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent


def replay():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2]==(3,12)
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert [v['id'] for v in owners]==['challenge','reference','critic']
    assert all(v['task'] and (HERE / v['file']).is_file() for v in owners)
    for doc in ('Review.md','Handoffs.md','critic/Review.md'):
        assert (HERE / doc).is_file()
    records={v['id']:runpy.run_path(str(HERE/v['file']))['verify']() for v in owners}
    claims,ranking,privacy=records.values()
    assert claims['positions_with_new_gecko_page']==ranking['gecko_ok']==claims['positions_with_quote_attempts']
    assert claims['http_200']==privacy['http_200']
    assert claims['refusal_codes']==privacy['reasons']
    assert ranking['counts']['A_assigned']==privacy['entries']['order']
    assert ranking['counts']['B_assigned']==privacy['entries']['build']
    assert claims['jupiter_entry']==len(ranking['attempts'])==sum(privacy['entries'].values())
    assert len(ranking['first'])==privacy['distinct_ordinals']
    assert claims['matched_8_dollar_amounts']==privacy['native_size_matches']==0
    assert ranking['order_changes']==8 and ranking['counts']['A_repeat']+ranking['counts']['B_repeat']==28
    assert claims['comparisons_with_both_methods']==privacy['verified_pairs']==0
    return records


def verify():
    records=replay()
    assert json.loads(json.dumps(records))==json.loads((HERE/'Receipt.json').read_bytes())
    return dict(seals=records['critic']['sealed_files'],originals=len(records['reference']['first']),
                repeat_slots=28,assigned=records['challenge']['jupiter_entry'],
                sale_starts=records['challenge']['jupiter_exit'],
                matched_groups=records['challenge']['comparisons_with_both_methods'],
                new_external_requests=0)


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
