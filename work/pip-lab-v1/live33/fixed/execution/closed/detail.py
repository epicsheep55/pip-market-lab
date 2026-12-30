"""A separate diagnostic proposal for future public refusals. It never selects a request."""
from enum import Enum


class Cause(Enum):
    NONOBJECT = 'nonobject_reply'
    DETOUR_SHAPE = 'unsupported_detour_shape'
    DETOUR_HOP = 'unsupported_detour_hop'
    DETOUR_ACCOUNTED = 'accounted_detour_refused'
    DETOUR_SPLIT = 'unsupported_split_detour'
    POOL_KEY = 'pool_key_mismatch'
    POOL_LABEL = 'venue_label_mismatch'
    POOL_PORTIONS = 'second_audited_portion'
    POOL_DECODE = 'decoded_pool_set_mismatch'
    PROVIDER = 'router_mode_or_error'
    NO_PLAN = 'missing_or_unsupported_plan'
    ACCOUNTING = 'hop_accounting'
    OUTPUT = 'output_or_unused_hop'
    DIRECT = 'direct_route_required'
    ORDER_LIMIT = 'order_impact_limit'
    PRECISE_LIMIT = 'exact_decimal_impact_limit'
    MIRROR_LIMIT = 'dual_field_impact_limit'
    BUILD_LIMIT = 'build_ratio_limit_before_decode'


ALLOWED = {
    'response':frozenset({Cause.NONOBJECT,Cause.DETOUR_SHAPE,Cause.DETOUR_HOP,
                          Cause.DETOUR_ACCOUNTED,Cause.DETOUR_SPLIT}),
    'wrong_pool':frozenset({Cause.POOL_KEY,Cause.POOL_LABEL,Cause.POOL_PORTIONS,Cause.POOL_DECODE}),
    'route_refused':frozenset({Cause.PROVIDER,Cause.NO_PLAN,Cause.ACCOUNTING,Cause.OUTPUT,Cause.DIRECT}),
    'impact':frozenset({Cause.ORDER_LIMIT,Cause.PRECISE_LIMIT,Cause.MIRROR_LIMIT,Cause.BUILD_LIMIT})
}


def annotate(error,cause):
    """Attach only the original local branch, keeping the exception and its message."""
    if type(cause) is Cause and isinstance(error,Exception):
        error._local_refusal=cause
    return error


def at_catch(error):
    """For the existing Unavailable catch. Never serialize text, traceback or provider fields."""
    value=vars(error).get('_local_refusal') if isinstance(error,Exception) else None
    return value if type(value) is Cause else None


def detail(cause,leg,legacy):
    """Emit an optional, compatible closed-vocabulary measurement, or unknown."""
    if type(cause) is not Cause or type(leg) is not str or leg not in ('entry','exit'):
        return 'unknown'
    if type(legacy) is str:
        for group,allowed in ALLOWED.items():
            if legacy==leg+'_'+group and cause in allowed:
                return cause.value
    return 'unknown'
