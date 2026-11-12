"""UNIT_TEST_ONLY isolated pagination contracts; no acceptance-market series."""
import pytest
from hypothesis import given, strategies as st

from storage.phase2.reference_pagination import checked_page, recover_interval, ContinuityError


def trade(identity):
    return dict(a=identity,T=1000,p='100.0',q='0.01',m=False,f=identity*10,l=identity*10+7)


def test_bootstrap_prefix_and_underlying_ids_do_not_become_gaps():
    result=checked_page([trade(101),trade(100)],from_id=None)
    assert result.next_id==102 and [r['a'] for r in result.rows]==[100,101]
    # f/l are individual execution IDs, not aggregate sequence numbers.
    assert result.rows[0]['l']+1 != result.rows[1]['f']


def test_inclusive_cursor_never_skips_next_id():
    result=checked_page([trade(200),trade(201)],from_id=200)
    assert result.next_id==202
    with pytest.raises(ContinuityError,match='unresolved aggregate interval'):
        checked_page([trade(201)],from_id=200)


def test_cursor_order_does_not_use_timestamp_or_individual_trade_ids():
    first,second=trade(100),trade(101)
    first['T']=2000; second['T']=1000
    result=checked_page([second,first],from_id=100)
    assert [r['a'] for r in result.rows]==[100,101] and result.next_id==102


def test_duplicate_and_conflict():
    result=checked_page([trade(100),trade(100)],from_id=100)
    assert result.duplicates==1 and len(result.rows)==1
    bad=trade(100); bad['q']='1.0'
    with pytest.raises(ContinuityError,match='conflicting'):
        checked_page([trade(100),bad],from_id=100)


@pytest.mark.parametrize('values,expected', [([100,102],'unresolved'),([99,100],'ignored')])
def test_holes_or_ignored_cursor_fail_closed(values,expected):
    with pytest.raises(ContinuityError,match=expected):
        checked_page([trade(i) for i in values],from_id=100)


def test_empty_page_does_not_advance_cursor():
    result=checked_page([],from_id=100)
    assert not result.rows and result.next_id==100
    result=recover_interval(lambda cursor,limit: [],start_id=100,end_id=200)
    assert result['status']=='INSUFFICIENT_DATA' and result['next_id']==100


def test_recovery_is_bounded_and_uses_inclusive_cursor():
    calls=[]
    def fetch(cursor,limit):
        calls.append((cursor,limit))
        return [trade(i) for i in range(cursor,cursor+limit)]
    result=recover_interval(fetch,start_id=100,end_id=2600,max_pages=3)
    assert calls==[(100,1000),(1100,1000),(2100,501)]
    assert result['status']=='VERIFIED_INTERVAL' and len(result['rows'])==2501
    calls.clear()
    result=recover_interval(fetch,start_id=100,end_id=2600,max_pages=1)
    assert result['status']=='INSUFFICIENT_DATA' and len(calls)==1


def test_unknown_server_hole_is_not_invented():
    with pytest.raises(ContinuityError):
        recover_interval(lambda c,n: [trade(c+1)],start_id=100,end_id=110)


@given(st.integers(min_value=0,max_value=10**12),st.integers(min_value=1,max_value=100))
def test_sorting_and_duplicate_order_cannot_create_gaps(start,size):
    rows=[trade(i) for i in reversed(range(start,start+size))]
    result=checked_page(rows+[rows[0]],from_id=start)
    assert result.next_id==start+size and len(result.rows)==size and result.duplicates==1


@pytest.mark.parametrize('args',[dict(start_id=-1,end_id=0),dict(start_id=2,end_id=1),
                                dict(start_id=0,end_id=10,max_pages=33)])
def test_invalid_recovery_bounds(args):
    with pytest.raises(ValueError): recover_interval(lambda c,n: [],**args)
